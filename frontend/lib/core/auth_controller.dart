import 'package:flutter/foundation.dart';

import 'api_client.dart';
import 'app_storage.dart';

class AuthController extends ChangeNotifier {
  AuthController(this.storage);

  final AppStorage storage;

  ApiClient? api;
  Map<String, dynamic>? user;
  bool initializing = true;

  Future<void> restoreSession() async {
    final server = await storage.serverUrl();
    final token = await storage.token();
    if (server != null && server.isNotEmpty && token != null) {
      api = ApiClient(serverUrl: server, token: token);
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
    initializing = false;
    notifyListeners();
  }

  Future<void> login(String serverUrl, String email, String password) async {
    final normalized = ApiClient.normalizeServerUrl(serverUrl);
    final client = ApiClient(serverUrl: normalized);
    final resp = await client.post('/v1/auth/login', body: {'email': email, 'password': password});
    await storage.setServerUrl(normalized);
    await storage.setToken(resp['access_token'] as String);
    api = ApiClient(serverUrl: normalized, token: resp['access_token'] as String);
    user = await api!.get('/v1/auth/me');
    notifyListeners();
  }

  Future<void> loginWithOidcCode(String code) async {
    final client = api!;
    final resp = await client.get('/v1/auth/oidc/callback', query: {'code': code});
    await storage.setToken(resp['access_token'] as String);
    client.token = resp['access_token'] as String;
    user = await client.get('/v1/auth/me');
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

  Future<void> logout() async {
    await storage.setToken(null);
    api = null;
    user = null;
    notifyListeners();
  }

  String get displayName => (user?['name'] ?? user?['email'] ?? '').toString();

  String? get avatarUrl => user?['avatar_url']?.toString();
}
