import 'dart:convert';

import 'package:http/http.dart' as http;

class ApiException implements Exception {
  ApiException(this.statusCode, this.detail);

  final int statusCode;
  final String detail;

  @override
  String toString() => 'ApiException($statusCode): $detail';
}

class ApiClient {
  ApiClient({required String serverUrl, this.token, this.instanceId = 'default'})
      : serverUrl = normalizeServerUrl(serverUrl);

  String serverUrl;
  String? token;
  String instanceId;

  static String normalizeServerUrl(String url) {
    var u = url.trim();
    if (!u.startsWith('http://') && !u.startsWith('https://')) {
      u = 'https://$u';
    }
    while (u.endsWith('/')) {
      u = u.substring(0, u.length - 1);
    }
    return u;
  }

  Map<String, String> get _headers => {
        'Content-Type': 'application/json',
        'X-Instance-ID': instanceId,
        if (token != null) 'Authorization': 'Bearer $token',
      };

  Uri _uri(String path, [Map<String, String>? query]) =>
      Uri.parse('$serverUrl$path').replace(queryParameters: query);

  Future<dynamic> get(String path, {Map<String, String>? query}) => _send('GET', path, query: query);

  Future<dynamic> post(String path, {Object? body}) => _send('POST', path, body: body);

  Future<dynamic> put(String path, {Object? body}) => _send('PUT', path, body: body);

  Future<dynamic> patch(String path, {Object? body}) => _send('PATCH', path, body: body);

  Future<dynamic> delete(String path) => _send('DELETE', path);

  Future<dynamic> _send(String method, String path, {Object? body, Map<String, String>? query}) async {
    final request = http.Request(method, _uri(path, query))
      ..headers.addAll(_headers)
      ..body = body is String ? body : jsonEncode(body ?? {});
    final resp = await http.Response.fromStream(await request.send());
    return _handle(resp);
  }

  Future<dynamic> uploadFile(
    String path,
    String field,
    List<int> bytes,
    String filename,
    String contentType,
  ) async {
    final request = http.MultipartRequest('POST', _uri(path));
    request.headers['X-Instance-ID'] = instanceId;
    if (token != null) {
      request.headers['Authorization'] = 'Bearer $token';
    }
    request.files.add(
      http.MultipartFile.fromBytes(field, bytes, filename: filename, contentType: http.MediaType.parse(contentType)),
    );
    final resp = await http.Response.fromStream(await request.send());
    return _handle(resp);
  }

  dynamic _handle(http.Response resp) {
    if (resp.statusCode >= 400) {
      var detail = resp.body;
      try {
        final decoded = jsonDecode(resp.body);
        if (decoded is Map && decoded['detail'] != null) {
          detail = decoded['detail'].toString();
        }
      } catch (_) {
        // keep raw body
      }
      throw ApiException(resp.statusCode, detail);
    }
    if (resp.body.isEmpty) {
      return null;
    }
    return jsonDecode(resp.body);
  }
}
