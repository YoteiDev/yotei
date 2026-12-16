import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/auth_controller.dart';

class NotificationsPage extends StatefulWidget {
  const NotificationsPage({super.key});

  @override
  State<NotificationsPage> createState() => _NotificationsPageState();
}

class _NotificationsPageState extends State<NotificationsPage> {
  List<dynamic> _items = [];
  bool _loading = true;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final api = context.read<AuthController>().api;
    if (api == null) {
      return;
    }
    try {
      final items = await api.get('/v1/auth/me/inbox') as List<dynamic>;
      if (mounted) {
        setState(() {
          _items = items;
          _loading = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() => _loading = false);
      }
    }
  }

  Future<void> _markRead(String id) async {
    final api = context.read<AuthController>().api!;
    try {
      await api.post('/v1/auth/me/inbox/$id/read');
      await _load();
    } catch (_) {}
  }

  Future<void> _markAllRead() async {
    final api = context.read<AuthController>().api!;
    try {
      await api.post('/v1/auth/me/inbox/read-all');
      await _load();
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    final unread = _items.where((e) => e['read'] != true).length;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Benachrichtigungen'),
        actions: [
          if (unread > 0)
            TextButton(onPressed: _markAllRead, child: Text('Alle gelesen ($unread)')),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: _load,
              child: _items.isEmpty
                  ? const Center(child: Text('Keine Benachrichtigungen.'))
                  : ListView.builder(
                      itemCount: _items.length,
                      itemBuilder: (context, i) {
                        final n = _items[i] as Map<String, dynamic>;
                        final read = n['read'] == true;
                        return ListTile(
                          leading: Icon(
                            n['ntype'] == 'trip_invite' ? Icons.luggage : Icons.notifications,
                            color: read ? null : Theme.of(context).colorScheme.primary,
                          ),
                          title: Text(n['title']?.toString() ?? '', style: TextStyle(fontWeight: read ? null : FontWeight.bold)),
                          subtitle: Text('${n['body'] ?? ''}\n${n['created_at'] ?? ''}'),
                          isThreeLine: true,
                          onTap: () => _markRead(n['id'].toString()),
                        );
                      },
                    ),
            ),
    );
  }
}
