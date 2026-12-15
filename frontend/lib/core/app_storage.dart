import 'package:flutter_secure_storage/flutter_secure_storage.dart';

class AppStorage {
  static const _serverUrlKey = 'server_url';
  static const _tokenKey = 'access_token';
  static const _localeKey = 'locale';
  static const _avatarUrlKey = 'avatar_url';

  final FlutterSecureStorage _secure = const FlutterSecureStorage();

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
}
