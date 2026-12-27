import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import 'local_store.dart';

class ApiException implements Exception {
  ApiException(this.statusCode, this.detail);

  final int statusCode;
  final String detail;

  @override
  String toString() => 'ApiException($statusCode): $detail';
}

class ApiClient {
  ApiClient({required String serverUrl, this.token, this.instanceId = 'default', LocalStore? store})
      : serverUrl = normalizeServerUrl(serverUrl),
        store = store ?? LocalStore();

  String serverUrl;
  String? token;
  String instanceId;
  final LocalStore store;

  /// true, sobald ein Request an der Netzwerkverbindung scheitert (Offline-Modus)
  final ValueNotifier<bool> offline = ValueNotifier(false);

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
    final uri = _uri(path, query);
    try {
      final result = await _sendNetwork(method, uri, body);
      final wasOffline = offline.value;
      offline.value = false;
      if (wasOffline) {
        // Verbindung wieder da -> Outbox abarbeiten und Cache aktualisieren lassen
        unawaited(syncOutbox());
      }
      if (method == 'GET') {
        await store.putCache(uri.toString(), result);
      }
      return result;
    } on http.ClientException {
      // Netzwerk weg -> Offline-Modus
      offline.value = true;
      if (method == 'GET') {
        final cached = await store.getCache(uri.toString());
        if (cached != null) {
          return cached;
        }
      } else {
        // Schreibzugriff in die Outbox legen, später synchronisieren
        await store.enqueue(method, uri.toString(), body);
        await _applyOptimistic(method, uri, body);
        throw ApiException(0, 'Offline — die Änderung wird bei Verbindung automatisch synchronisiert');
      }
      rethrow;
    }
  }

  Future<dynamic> _sendNetwork(String method, Uri uri, Object? body) async {
    final request = http.Request(method, uri)
      ..headers.addAll(_headers)
      ..body = body is String ? body : jsonEncode(body ?? {});
    final resp = await http.Response.fromStream(await request.send());
    return _handle(resp);
  }

  /// Optimistische lokale Spiegelung einer queued Mutation im Lese-Cache,
  /// damit die UI den neuen Stand sofort anzeigt (als pending markiert).
  Future<void> _applyOptimistic(String method, Uri uri, Object? body) async {
    final path = uri.path;
    final bodyMap = body is Map<String, dynamic>
        ? body
        : (body is String && body.isNotEmpty ? jsonDecode(body) as Map<String, dynamic> : <String, dynamic>{});
    final entries = await store.allCacheEntries();
    Future<void> updateList(String keyPrefix, bool Function(dynamic) test) async {
      for (final entry in entries.entries) {
        if (!entry.key.startsWith(keyPrefix)) {
          continue;
        }
        final list = (jsonDecode(entry.value) as List).cast<Map<String, dynamic>>();
        var changed = false;
        if (method == 'POST') {
          list.add({...bodyMap, 'id': 'local:${DateTime.now().millisecondsSinceEpoch}', 'pending': true});
          changed = true;
        } else {
          list.removeWhere((e) {
            final hit = test(e);
            if (hit && method == 'DELETE') {
              changed = true;
              return true;
            }
            return false;
          });
          if (method == 'PATCH') {
            for (var i = 0; i < list.length; i++) {
              if (test(list[i])) {
                list[i] = {...list[i], ...bodyMap, 'pending': true};
                changed = true;
              }
            }
          }
        }
        if (changed) {
          await store.putCache(entry.key, list);
        }
      }
    }

    if (RegExp(r'^/v1/trips/[^/]+/itinerary$').hasMatch(path) && method == 'POST') {
      await updateList('$serverUrl/v1/trips/', (e) => false);
    } else if (RegExp(r'^/v1/itinerary/[^/]+$').hasMatch(path)) {
      final id = path.split('/').last;
      await updateList('$serverUrl/v1/trips/', (e) => e['id']?.toString() == id || e['id']?.toString() == 'itinerary_item:$id');
    } else if (path == '/v1/pois' && method == 'POST') {
      await updateList('$serverUrl/v1/pois', (e) => false);
    } else if (RegExp(r'^/v1/pois/[^/]+$').hasMatch(path)) {
      final id = path.split('/').last;
      await updateList('$serverUrl/v1/pois', (e) => e['id']?.toString() == id || e['id']?.toString() == 'poi:$id');
    } else if (path == '/v1/trips' && method == 'POST') {
      await updateList('$serverUrl/v1/trips', (e) => false);
    }
  }

  /// Outbox abarbeiten (nach Login / bei wiederhergestellter Verbindung)
  Future<int> syncOutbox() async {
    var synced = 0;
    for (final item in await store.outboxItems()) {
      try {
        final body = item['body'] as String?;
        await _sendNetwork(item['method'] as String, Uri.parse(item['path'] as String), body);
        await store.dequeue(item['id'] as int);
        synced++;
      } catch (_) {
        break; // bleibt in der Outbox, Versuch beim nächsten Sync
      }
    }
    if (synced > 0) {
      offline.value = false;
      await store.clearCache(); // nächster Read lädt frisch vom Server
    }
    return synced;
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
