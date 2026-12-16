import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';
import 'package:share_plus/share_plus.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';

class TripInvitePage extends StatefulWidget {
  const TripInvitePage({super.key, required this.tripId, required this.tripTitle});

  final String tripId;
  final String tripTitle;

  @override
  State<TripInvitePage> createState() => _TripInvitePageState();
}

class _TripInvitePageState extends State<TripInvitePage> {
  List<dynamic> _members = [];
  List<dynamic> _invites = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final api = context.read<AuthController>().api!;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final members = await api.get('/v1/trips/${widget.tripId}/members') as List<dynamic>;
      final invites = await api.get('/v1/trips/${widget.tripId}/invites') as List<dynamic>;
      if (mounted) {
        setState(() {
          _members = members;
          _invites = invites;
          _loading = false;
        });
      }
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _error = e.detail;
          _loading = false;
        });
      }
    }
  }

  Future<bool> _confirm(String title, String message) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title),
        content: Text(message),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Abbrechen')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: Theme.of(context).colorScheme.error),
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Ja, entfernen'),
          ),
        ],
      ),
    );
    return ok == true;
  }

  Future<void> _revokeInvite(String inviteId, String email) async {
    if (!await _confirm('Einladung widerrufen?', 'Die Einladung für $email wird widerrufen. Der Link funktioniert nicht mehr.')) {
      return;
    }
    final api = context.read<AuthController>().api!;
    try {
      await api.delete('/v1/trips/${widget.tripId}/invites/$inviteId');
      await _load();
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
      }
    }
  }

  Future<void> _removeMember(String userId, String label) async {
    if (!await _confirm('Teilnehmer entfernen?', '$label wird aus der Reise entfernt.')) {
      return;
    }
    final api = context.read<AuthController>().api!;
    try {
      await api.delete('/v1/trips/${widget.tripId}/participants/$userId');
      await _load();
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
      }
    }
  }

  Future<void> _changeRole(String userId, String role) async {
    final api = context.read<AuthController>().api!;
    try {
      await api.patch('/v1/trips/${widget.tripId}/participants/$userId', body: {'role': role});
      await _load();
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
      }
    }
  }

  Future<void> _addExistingUser() async {
    final api = context.read<AuthController>().api!;
    final qController = TextEditingController();
    List<dynamic> results = [];
    String role = 'viewer';
    await showDialog(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, setDialogState) => AlertDialog(
          title: const Text('Bestehenden Nutzer einladen'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: qController,
                decoration: const InputDecoration(labelText: 'Name oder E-Mail suchen', prefixIcon: Icon(Icons.search)),
                onChanged: (q) async {
                  if (q.trim().length < 2) {
                    setDialogState(() => results = []);
                    return;
                  }
                  try {
                    results = await api.get('/v1/auth/users/search', query: {'q': q.trim()}) as List<dynamic>;
                  } catch (_) {
                    results = [];
                  }
                  setDialogState(() {});
                },
              ),
              const SizedBox(height: 8),
              for (final r in results)
                ListTile(
                  dense: true,
                  title: Text(r['name']?.toString() ?? r['email'].toString()),
                  subtitle: Text(r['email'].toString()),
                  onTap: () async {
                    try {
                      await api.post('/v1/trips/${widget.tripId}/participants', body: {
                        'user_id': r['id'],
                        'role': role,
                      });
                      if (context.mounted) {
                        Navigator.of(context).pop();
                        _load();
                      }
                    } on ApiException catch (e) {
                      if (context.mounted) {
                        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
                      }
                    }
                  },
                ),
              const SizedBox(height: 8),
              DropdownButtonFormField<String>(
                value: role,
                decoration: const InputDecoration(labelText: 'Rolle'),
                items: const [
                  DropdownMenuItem(value: 'viewer', child: Text('Viewer')),
                  DropdownMenuItem(value: 'editor', child: Text('Editor')),
                ],
                onChanged: (v) => setDialogState(() => role = v ?? role),
              ),
            ],
          ),
          actions: [
            TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Schließen')),
          ],
        ),
      ),
    );
  }

  Future<void> _createInviteLink() async {
    final api = context.read<AuthController>().api!;
    final emailController = TextEditingController();
    String role = 'viewer';
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, setDialogState) => AlertDialog(
          title: const Text('Einladungs-Link erstellen'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              TextField(
                controller: emailController,
                decoration: const InputDecoration(labelText: 'E-Mail (optional)', prefixIcon: Icon(Icons.email)),
                keyboardType: TextInputType.emailAddress,
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                value: role,
                decoration: const InputDecoration(labelText: 'Rolle für den Link'),
                items: const [
                  DropdownMenuItem(value: 'viewer', child: Text('Viewer')),
                  DropdownMenuItem(value: 'editor', child: Text('Editor')),
                ],
                onChanged: (v) => setDialogState(() => role = v ?? role),
              ),
            ],
          ),
          actions: [
            TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Abbrechen')),
            FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('Link erstellen')),
          ],
        ),
      ),
    );
    if (ok != true || !mounted) {
      return;
    }
    try {
      final email = emailController.text.trim();
      final resp = await api.post('/v1/trips/${widget.tripId}/invites', body: {
        'email': email.isEmpty ? 'link-only@invite.local' : email,
        'role': role,
      }) as Map<String, dynamic>;
      final link = resp['link']?.toString() ?? '';
      if (mounted) {
        _load();
        showDialog(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('Einladungs-Link'),
            content: SelectableText(link),
            actions: [
              TextButton(
                onPressed: () {
                  Clipboard.setData(ClipboardData(text: link));
                  Navigator.of(context).pop();
                  ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Link kopiert')));
                },
                child: const Text('Kopieren'),
              ),
              FilledButton.icon(
                onPressed: () {
                  Share.share(link, subject: 'Yotei Einladung: ${widget.tripTitle}');
                  Navigator.of(context).pop();
                },
                icon: const Icon(Icons.share),
                label: const Text('Teilen'),
              ),
            ],
          ),
        );
      }
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: Text('Einladen: ${widget.tripTitle}')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: _load,
              child: ListView(
                padding: const EdgeInsets.all(16),
                children: [
                  if (_error != null) Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                  Row(
                    children: [
                      Expanded(
                        child: FilledButton.icon(
                          onPressed: _addExistingUser,
                          icon: const Icon(Icons.person_add),
                          label: const Text('Nutzer hinzufügen'),
                        ),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: OutlinedButton.icon(
                          onPressed: _createInviteLink,
                          icon: const Icon(Icons.link),
                          label: const Text('Link erstellen'),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 20),
                  Text('Teilnehmer', style: Theme.of(context).textTheme.titleMedium),
                  const SizedBox(height: 8),
                  for (final m in _members)
                    Card(
                      child: ListTile(
                        leading: const Icon(Icons.person),
                        title: Text(m['name']?.toString().isNotEmpty == true ? m['name'].toString() : m['email'].toString()),
                        subtitle: Text(m['email'].toString()),
                        trailing: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            DropdownButton<String>(
                              value: m['role']?.toString(),
                              items: const [
                                DropdownMenuItem(value: 'owner', child: Text('Owner')),
                                DropdownMenuItem(value: 'editor', child: Text('Editor')),
                                DropdownMenuItem(value: 'viewer', child: Text('Viewer')),
                              ],
                              onChanged: (v) {
                                if (v != null) {
                                  _changeRole(m['user_id'].toString(), v);
                                }
                              },
                            ),
                            IconButton(
                              tooltip: 'Entfernen',
                              onPressed: () => _removeMember(
                                m['user_id'].toString(),
                                m['name']?.toString().isNotEmpty == true ? m['name'].toString() : m['email'].toString(),
                              ),
                              icon: const Icon(Icons.person_remove, color: Colors.red),
                            ),
                          ],
                        ),
                      ),
                    ),
                  const SizedBox(height: 20),
                  Text('Offene Einladungen', style: Theme.of(context).textTheme.titleMedium),
                  const SizedBox(height: 8),
                  if (_invites.isEmpty) const Text('Keine offenen Einladungen.'),
                  for (final inv in _invites)
                    Card(
                      child: ListTile(
                        leading: const Icon(Icons.mail_outline),
                        title: Text(inv['email'].toString()),
                        subtitle: Text('Rolle: ${inv['trip_role']} · Status: ${inv['status']}'),
                        trailing: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            IconButton(
                              tooltip: 'Link kopieren',
                              onPressed: () {
                                Clipboard.setData(ClipboardData(text: inv['link'].toString()));
                                ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Link kopiert')));
                              },
                              icon: const Icon(Icons.copy),
                            ),
                            IconButton(
                              tooltip: 'Link teilen',
                              onPressed: () => Share.share(inv['link'].toString(), subject: 'Yotei Einladung: ${widget.tripTitle}'),
                              icon: const Icon(Icons.share),
                            ),
                            IconButton(
                              tooltip: 'Widerrufen',
                              onPressed: () => _revokeInvite(inv['id'].toString(), inv['email'].toString()),
                              icon: const Icon(Icons.delete_outline, color: Colors.red),
                            ),
                          ],
                        ),
                      ),
                    ),
                ],
              ),
            ),
    );
  }
}
