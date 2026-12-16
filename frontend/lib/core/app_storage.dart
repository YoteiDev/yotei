import 'package:flutter_secure_storage/flutter_secure_storage.dart';

class AppStorage {
  static const _serverUrlKey = 'server_url';
  static const _tokenKey = 'access_token';
  static const _localeKey = 'locale';
  static const _avatarUrlKey = 'avatar_url';
  static const _biometricKey = 'biometric_enabled';
  static const _unlockedAtKey = 'unlocked_at';

  FlutterSecureStorage get _secure => const FlutterSecureStorage(
        aOptions: AndroidOptions(encryptedSharedPreferences: true),
        iOptions: IOSOptions(accessibility: KeychainAccessibility.first_unlock_this_device),
      );

  Future<String?> serverUrl() => _secure.read(key: _serverUrlKey);

  Future<void> setServerUrl(String url) => _secure.write(key: _serverUrlKey, value: url);

  Future<String?> token() => _secure.read(key: _tokenKey);

  Future<void> setToken(String? token) async {
    if (token == null) {
      await _secure.delete(key: _tokenKey);
    } else {
      await _secure.write(key: _tokenKey, value: token);
    }
  }

  Future<String> locale() async => (await _secure.read(key: _localeKey)) ?? 'de';

  Future<void> setLocale(String locale) => _secure.write(key: _localeKey, value: locale);

  Future<String?> avatarUrl() => _secure.read(key: _avatarUrlKey);

  Future<void> setAvatarUrl(String? url) async {
    if (url == null) {
      await _secure.delete(key: _avatarUrlKey);
    } else {
      await _secure.write(key: _avatarUrlKey, value: url);
    }
  }

  Future<bool> biometricEnabled() async => (await _secure.read(key: _biometricKey)) == '1';

  Future<void> setBiometricEnabled(bool enabled) =>
      _secure.write(key: _biometricKey, value: enabled ? '1' : '0');

  static const _themeKey = 'theme';

  Future<String> theme() async => (await _secure.read(key: _themeKey)) ?? 'dark';

  Future<void> setTheme(String theme) => _secure.write(key: _themeKey, value: theme);

  Future<int?> unlockedAt() async => int.tryParse((await _secure.read(key: _unlockedAtKey)) ?? '');

  Future<void> setUnlockedAt(int epochMillis) =>
      _secure.write(key: _unlockedAtKey, value: epochMillis.toString());
}
