import 'dart:async';

import 'package:flutter/material.dart';
import 'package:local_auth/local_auth.dart';

import 'api_client.dart';
import 'app_storage.dart';

const int kLockGraceMillis = 60 * 1000;

class AuthController extends ChangeNotifier {
  AuthController(this.storage);

  final AppStorage storage;
  final LocalAuthentication localAuth = LocalAuthentication();

  ApiClient? api;
  Map<String, dynamic>? user;
  bool initializing = true;
  bool locked = false;
  bool biometricAvailable = false;
  bool biometricEnabled = false;
  final ValueNotifier<ThemeMode> themeMode = ValueNotifier(ThemeMode.dark);

  Future<void> setTheme(String theme) async {
    await storage.setTheme(theme);
    themeMode.value = theme == 'light' ? ThemeMode.light : theme == 'system' ? ThemeMode.system : ThemeMode.dark;
  }

  Future<void> restoreSession() async {
    final server = await storage.serverUrl();
    final token = await storage.token();
    if (server != null && server.isNotEmpty && token != null) {
      api = ApiClient(serverUrl: server, token: token);
      unawaited(api!.syncOutbox());
      try {
        user = await api!.get('/v1/auth/me');
        final avatar = await storage.avatarUrl();
        if (avatar != null) {
          user = {...user!, 'avatar_url': avatar};
        }
      } catch (_) {
        await storage.setToken(null);
        api = null;
        user = null;
      }
    }
    biometricEnabled = await storage.biometricEnabled();
    final storedTheme = await storage.theme();
    themeMode.value = storedTheme == 'light'
        ? ThemeMode.light
        : storedTheme == 'system'
            ? ThemeMode.system
            : ThemeMode.dark;
    if (user != null) {
      try {
        final supported = await localAuth.isDeviceSupported();
        final available = supported ? await localAuth.getAvailableBiometrics() : <BiometricType>[];
        biometricAvailable = supported && available.isNotEmpty;
      } catch (_) {
        biometricAvailable = false;
      }
      locked = await _shouldLock();
    }
    initializing = false;
    notifyListeners();
  }

  Future<bool> _shouldLock() async {
    if (!biometricEnabled) {
      return false;
    }
    final ts = await storage.unlockedAt();
    if (ts == null) {
      return true;
    }
    return DateTime.now().millisecondsSinceEpoch - ts > kLockGraceMillis;
  }

  Future<void> checkLockOnResume() async {
    if (user != null && !locked && await _shouldLock()) {
      locked = true;
      notifyListeners();
    }
  }

  Future<void> setBiometricEnabled(bool enabled) async {
    await storage.setBiometricEnabled(enabled);
    biometricEnabled = enabled;
    if (enabled) {
      await unlock();
    }
    notifyListeners();
  }

  Future<bool> unlock() async {
    bool ok = false;
    try {
      ok = await localAuth.authenticate(
        localizedReason: 'Yotei entsperren',
        options: const AuthenticationOptions(stickyAuth: true, biometricOnly: false),
      );
    } catch (_) {
      ok = false;
    }
    if (ok) {
      locked = false;
      await storage.setUnlockedAt(DateTime.now().millisecondsSinceEpoch);
      notifyListeners();
    }
    return ok;
  }

  Future<void> login(String serverUrl, String email, String password, {String? otpCode}) async {
    final normalized = ApiClient.normalizeServerUrl(serverUrl);
    final client = ApiClient(serverUrl: normalized);
    final resp = await client.post('/v1/auth/login', body: {
      'email': email,
      'password': password,
      if (otpCode != null && otpCode.isNotEmpty) 'otp_code': otpCode,
    });
    final token = resp['access_token']?.toString();
    if (token == null || token.isEmpty) {
      throw ApiException(500, 'Login-Antwort ohne access_token');
    }
    await loginWithAccessToken(normalized, token);
  }

  Future<void> loginWithAccessToken(String serverUrl, String accessToken) async {
    final normalized = ApiClient.normalizeServerUrl(serverUrl);
    await storage.setServerUrl(normalized);
    await storage.setToken(accessToken);
    api = ApiClient(serverUrl: normalized, token: accessToken);
    unawaited(api!.syncOutbox());
    user = await api!.get('/v1/auth/me');
    await storage.setUnlockedAt(DateTime.now().millisecondsSinceEpoch);
    locked = false;
    notifyListeners();
  }

  Future<void> loginWithOidcCode(String code) async {
    final client = api!;
    final resp = await client.get('/v1/auth/oidc/callback', query: {'code': code});
    final token = resp['access_token']?.toString();
    if (token == null || token.isEmpty) {
      throw ApiException(500, 'SSO-Antwort ohne access_token');
    }
    await storage.setToken(token);
    client.token = token;
    user = await client.get('/v1/auth/me');
    await storage.setUnlockedAt(DateTime.now().millisecondsSinceEpoch);
    locked = false;
    notifyListeners();
  }

  Future<void> logout() async {
    try {
      await api?.post('/v1/auth/logout');
    } catch (_) {
      // best effort: local logout must always work
    }
    await storage.setToken(null);
    api = null;
    user = null;
    locked = false;
    notifyListeners();
  }

  void updateUser(Map<String, dynamic> me) {
    user = me;
    notifyListeners();
  }

  Future<void> setAvatarUrl(String url) async {
    await storage.setAvatarUrl(url);
    if (user != null) {
      user = {...user!, 'avatar_url': url};
    }
    notifyListeners();
  }

  String get displayName => (user?['name'] ?? user?['email'] ?? '').toString();

  String? get avatarUrl => user?['avatar_url']?.toString();
}
