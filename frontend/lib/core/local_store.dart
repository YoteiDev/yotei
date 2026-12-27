import 'dart:convert';

import 'package:path_provider/path_provider.dart';
import 'package:sqflite/sqflite.dart';

/// Lokaler Speicher (Offline First): Lese-Cache für GET-Responses + Outbox für Schreibzugriffe.
class LocalStore {
  static Database? _db;

  Future<Database> db() async {
    if (_db != null) {
      return _db!;
    }
    final dir = await getApplicationDocumentsDirectory();
    _db = await openDatabase(
      '${dir.path}/yotei_cache.db',
      version: 1,
      onCreate: (db, version) async {
        await db.execute(
          'CREATE TABLE cache (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at INTEGER NOT NULL)',
        );
        await db.execute(
          'CREATE TABLE outbox (id INTEGER PRIMARY KEY AUTOINCREMENT, method TEXT NOT NULL, path TEXT NOT NULL, body TEXT, created_at INTEGER NOT NULL)',
        );
      },
    );
    return _db!;
  }

  Future<void> putCache(String key, Object? value) async {
    final database = await db();
    await database.insert('cache', {
      'key': key,
      'value': jsonEncode(value),
      'updated_at': DateTime.now().millisecondsSinceEpoch,
    }, conflictAlgorithm: ConflictAlgorithm.replace);
  }

  Future<dynamic> getCache(String key) async {
    final database = await db();
    final rows = await database.query('cache', where: 'key = ?', whereArgs: [key]);
    if (rows.isEmpty) {
      return null;
    }
    return jsonDecode(rows.first['value'] as String);
  }

  Future<int> enqueue(String method, String path, Object? body) async {
    final database = await db();
    return database.insert('outbox', {
      'method': method,
      'path': path,
      'body': body == null ? null : (body is String ? body : jsonEncode(body)),
      'created_at': DateTime.now().millisecondsSinceEpoch,
    });
  }

  Future<List<Map<String, dynamic>>> outboxItems() async {
    final database = await db();
    return database.query('outbox', orderBy: 'created_at ASC');
  }

  Future<void> dequeue(int id) async {
    final database = await db();
    await database.delete('outbox', where: 'id = ?', whereArgs: [id]);
  }

  Future<Map<String, String>> allCacheEntries() async {
    final database = await db();
    final rows = await database.query('cache');
    return {for (final r in rows) r['key'] as String: r['value'] as String};
  }

  Future<void> clearCache() async {
    final database = await db();
    await database.delete('cache');
  }

  Future<int> outboxCount() async {
    final database = await db();
    final rows = await database.rawQuery('SELECT COUNT(*) AS c FROM outbox');
    return (rows.first['c'] as int?) ?? 0;
  }
}
