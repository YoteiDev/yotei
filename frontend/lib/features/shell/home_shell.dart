import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import 'package:package_info_plus/package_info_plus.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';
import '../expenses/expenses_page.dart';
import '../home/home_page.dart';
import '../ideas/ideas_page.dart';
import '../reviews/reviews_page.dart';
import '../notifications/notifications_page.dart';
import '../settings/settings_page.dart';
import '../trips/trip_invite_page.dart';
import '../trips/trip_page.dart';

class HomeShell extends StatefulWidget {
  const HomeShell({super.key});

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  static const int tabHome = 0;
  static const int tabTrip = 1;

  int _index = tabHome;
  List<dynamic> _trips = [];
  String? _selectedTripId;
  String? _versionWarning;

  static const _tabs = [
    (Icons.home, 'Home', HomePage.new),
    (Icons.luggage, 'Reise', null),
    (Icons.receipt_long, 'Ausgaben', ExpensesPage.new),
    (Icons.lightbulb, 'Ideen', IdeasPage.new),
    (Icons.rate_review, 'Rezensionen', ReviewsPage.new),
  ];

  @override
  void initState() {
    super.initState();
    // parallel laden, damit der Start nicht auf einzelne Requests wartet
    Future.wait([_loadTrips(), _applyStartView(), _checkVersionCompatibility()]);
  }

  static ({int major, int minor, int patch})? _coreVersion(String v) {
    final m = RegExp(r'^(\d+)\.(\d+)\.(\d+)').firstMatch(v.trim());
    if (m == null) return null;
    return (major: int.parse(m.group(1)!), minor: int.parse(m.group(2)!), patch: int.parse(m.group(3)!));
  }

  static int _cmpCore(({int major, int minor, int patch}) a, ({int major, int minor, int patch}) b) {
    if (a.major != b.major) return a.major - b.major;
    if (a.minor != b.minor) return a.minor - b.minor;
    return a.patch - b.patch;
  }

  Future<void> _checkVersionCompatibility() async {
    final api = context.read<AuthController>().api;
    if (api == null) {
      return;
    }
    try {
      final info = await PackageInfo.fromPlatform();
      final status = await api.get('/v1/status') as Map<String, dynamic>;
      final app = _coreVersion(info.version);
      final backend = _coreVersion(status['version']?.toString() ?? '');
      final minApp = _coreVersion(status['min_app_version']?.toString() ?? '');
      String? warn;
      if (app != null && backend != null && app.major != backend.major) {
        warn = 'App (${info.version}) und Backend (${status['version']}) haben unterschiedliche Hauptversionen — bitte aktualisieren.';
      } else if (app != null && minApp != null && _cmpCore(app, minApp) < 0) {
        warn = 'Diese App (${info.version}) ist älter als die benötigte Version ${status['min_app_version']} — bitte App aktualisieren.';
      }
      if (warn != null && mounted) {
        setState(() => _versionWarning = warn);
      }
    } catch (_) {
      // Versionsprüfung fehlgeschlagen -> keine Warnung anzeigen
    }
  }

  Future<void> _loadTrips() async {
    final api = context.read<AuthController>().api;
    if (api == null) {
      return;
    }
    try {
      final trips = await api.get('/v1/trips') as List<dynamic>;
      String? selected = _selectedTripId;
      if (selected == null || !trips.any((t) => t['id'] == selected)) {
        final results = await Future.wait([
          api.get('/v1/trips/active').then((a) => a is Map ? a['id']?.toString() : null).catchError((_) => null),
          Future<String?>.value(trips.isNotEmpty ? trips.first['id'].toString() : null),
        ]);
        selected = results.whereType<String>().firstOrNull;
      }
      if (mounted) {
        setState(() {
          _trips = trips;
          _selectedTripId = selected;
        });
      }
    } catch (_) {
      // trips dropdown stays empty
    }
  }

  Future<void> _applyStartView() async {
    final api = context.read<AuthController>().api;
    if (api == null) {
      return;
    }
    try {
      final prefs = await api.get('/v1/auth/me/prefs') as Map<String, dynamic>;
      final startView = prefs['start_view']?.toString() ?? 'home';
      var index = tabHome;
      if (startView != 'home') {
        index = tabTrip;
        if (startView == 'last_trip' && prefs['selected_trip_id'] != null) {
          _selectedTripId = prefs['selected_trip_id'].toString();
        }
        if (startView == 'active_trip') {
          try {
            final active = await api.get('/v1/trips/active');
            if (active is Map) {
              _selectedTripId = active['id']?.toString();
            }
          } catch (_) {
            // fallback: erste Reise
          }
        }
      }
      if (mounted) {
        setState(() => _index = index);
      }
    } catch (_) {
      // default: Home-Tab
    }
  }

  Future<void> _selectTrip(String? id) async {
    setState(() => _selectedTripId = id);
    final api = context.read<AuthController>().api;
    if (api != null && id != null) {
      try {
        await api.put('/v1/auth/me/prefs', body: {'selected_trip_id': id});
      } catch (_) {
        // Pref ist best effort
      }
    }
  }

  static const _newTripValue = '__new__';

  bool get _canCreateTrip {
    final auth = context.read<AuthController>();
    final api = auth.api;
    if (api == null || auth.user == null) {
      return false;
    }
    final role = (auth.user!['roles'] as Map?)?[api.instanceId]?.toString();
    return role == 'admin' || role == 'trip_creator';
  }

  Future<int> _unreadCount() async {
    final api = context.read<AuthController>().api;
    if (api == null) {
      return 0;
    }
    try {
      final items = await api.get('/v1/auth/me/inbox') as List<dynamic>;
      return items.where((e) => e['read'] != true).length;
    } catch (_) {
      return 0;
    }
  }

  Future<void> _createTrip() async {
    final api = context.read<AuthController>().api;
    if (api == null) {
      return;
    }
    final titleController = TextEditingController();
    final descController = TextEditingController();
    DateTime? startDate;
    DateTime? endDate;
    XFile? image;
    final formKey = GlobalKey<FormState>();
    final created = await showDialog<bool>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, setDialogState) => AlertDialog(
          title: const Text('Neue Reise'),
          content: SingleChildScrollView(
            child: Form(
              key: formKey,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  TextFormField(
                    controller: titleController,
                    autofocus: true,
                    decoration: const InputDecoration(labelText: 'Titel *', prefixIcon: Icon(Icons.luggage)),
                    validator: (v) => (v == null || v.trim().isEmpty) ? 'Titel fehlt' : null,
                  ),
                  const SizedBox(height: 12),
                  TextFormField(
                    controller: descController,
                    decoration: const InputDecoration(labelText: 'Beschreibung (optional)', prefixIcon: Icon(Icons.notes)),
                    maxLines: 2,
                  ),
                  const SizedBox(height: 12),
                  Row(
                    children: [
                      Expanded(
                        child: OutlinedButton.icon(
                          onPressed: () async {
                            final d = await showDatePicker(
                              context: context,
                              initialDate: startDate ?? DateTime.now(),
                              firstDate: DateTime(2020),
                              lastDate: DateTime(2100),
                            );
                            if (d != null) {
                              setDialogState(() => startDate = d);
                            }
                          },
                          icon: const Icon(Icons.calendar_today),
                          label: Text(startDate == null ? 'Start' : '${startDate!.year}-${startDate!.month.toString().padLeft(2, '0')}-${startDate!.day.toString().padLeft(2, '0')}'),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Expanded(
                        child: OutlinedButton.icon(
                          onPressed: () async {
                            final d = await showDatePicker(
                              context: context,
                              initialDate: endDate ?? startDate ?? DateTime.now(),
                              firstDate: DateTime(2020),
                              lastDate: DateTime(2100),
                            );
                            if (d != null) {
                              setDialogState(() => endDate = d);
                            }
                          },
                          icon: const Icon(Icons.calendar_today),
                          label: Text(endDate == null ? 'Ende' : '${endDate!.year}-${endDate!.month.toString().padLeft(2, '0')}-${endDate!.day.toString().padLeft(2, '0')}'),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  OutlinedButton.icon(
                    onPressed: () async {
                      final picked = await ImagePicker().pickImage(source: ImageSource.gallery, maxWidth: 1024, maxHeight: 1024);
                      if (picked != null) {
                        setDialogState(() => image = picked);
                      }
                    },
                    icon: const Icon(Icons.image),
                    label: Text(image == null ? 'Bild/Icon (optional)' : image!.name),
                  ),
                ],
              ),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Abbrechen')),
            FilledButton(
              onPressed: () {
                if (formKey.currentState!.validate()) {
                  Navigator.of(context).pop(true);
                }
              },
              child: const Text('Anlegen'),
            ),
          ],
        ),
      ),
    );
    if (created != true || !mounted) {
      return;
    }
    final navigator = Navigator.of(context);
    try {
      final trip = await api.post('/v1/trips', body: {
        'title': titleController.text.trim(),
        'description': descController.text.trim().isEmpty ? null : descController.text.trim(),
        'start_date': startDate?.toIso8601String().substring(0, 10),
        'end_date': endDate?.toIso8601String().substring(0, 10),
      }) as Map<String, dynamic>;
      if (image != null) {
        try {
          final bytes = await image!.readAsBytes();
          await api.uploadFile(
            '/v1/trips/${trip['id']}/image',
            'file',
            bytes,
            image!.name,
            image!.mimeType ?? 'image/jpeg',
          );
        } catch (_) {
          // Bild ist optional
        }
      }
      await _loadTrips();
      if (mounted) {
        await _selectTrip(trip['id']?.toString());
        setState(() => _index = tabTrip);
        navigator.push(
          MaterialPageRoute(
            builder: (_) => TripInvitePage(tripId: trip['id'].toString(), tripTitle: trip['title']?.toString() ?? 'Reise'),
          ),
        );
      }
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
      }
    }
  }

  Map<String, dynamic>? get _selectedTrip {
    for (final t in _trips) {
      if (t['id'].toString() == _selectedTripId) {
        return t as Map<String, dynamic>;
      }
    }
    return null;
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    final api = auth.api;
    final selectedTitle = _selectedTrip != null
        ? (_selectedTrip!['title']?.toString() ?? 'Reise')
        : 'Reise wählen';
    return Scaffold(
      appBar: AppBar(
        title: PopupMenuButton<String>(
          onSelected: (value) {
            if (value == _newTripValue) {
              _createTrip();
            } else {
              _selectTrip(value);
            }
          },
          itemBuilder: (context) => [
            for (final t in _trips)
              PopupMenuItem<String>(
                value: t['id'].toString(),
                child: Row(
                  children: [
                    if (_selectedTripId == t['id'].toString()) const Icon(Icons.check, size: 18),
                    if (_selectedTripId == t['id'].toString()) const SizedBox(width: 8),
                    Expanded(child: Text(t['title']?.toString() ?? t['id'].toString())),
                  ],
                ),
              ),
            if (_canCreateTrip) ...[
              const PopupMenuDivider(),
              const PopupMenuItem<String>(
                value: _newTripValue,
                child: Row(
                  children: [
                    Icon(Icons.add),
                    SizedBox(width: 8),
                    Text('Neue Reise'),
                  ],
                ),
              ),
            ],
          ],
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Flexible(child: Text(selectedTitle, overflow: TextOverflow.ellipsis)),
              const Icon(Icons.arrow_drop_down),
            ],
          ),
        ),
        actions: [
          FutureBuilder<int>(
            future: _unreadCount(),
            builder: (context, snapshot) {
              final unread = snapshot.data ?? 0;
              return IconButton(
                tooltip: 'Benachrichtigungen',
                onPressed: () {
                  Navigator.of(context).push(MaterialPageRoute(builder: (_) => const NotificationsPage()));
                },
                icon: Badge(
                  isLabelVisible: unread > 0,
                  label: Text('$unread'),
                  child: const Icon(Icons.notifications_outlined),
                ),
              );
            },
          ),
          IconButton(
            tooltip: 'Einstellungen',
            onPressed: () {
              Navigator.of(context).push(MaterialPageRoute(builder: (_) => const SettingsPage()));
            },
            icon: CircleAvatar(
              radius: 16,
              backgroundImage: auth.avatarUrl != null ? NetworkImage(auth.avatarUrl!) : null,
              child: auth.avatarUrl == null
                  ? Text(auth.displayName.isNotEmpty ? auth.displayName[0].toUpperCase() : '?')
                  : null,
            ),
          ),
        ],
      ),
      body: Column(
        children: [
          if (_versionWarning != null)
            MaterialBanner(
              backgroundColor: Theme.of(context).colorScheme.errorContainer,
              leading: Icon(Icons.warning_amber, color: Theme.of(context).colorScheme.error),
              content: Text(_versionWarning!),
              actions: [
                TextButton(
                  onPressed: () => setState(() => _versionWarning = null),
                  child: const Text('Ausblenden'),
                ),
              ],
            ),
          if (api != null)
            ValueListenableBuilder<bool>(
              valueListenable: api.offline,
              builder: (context, offline, _) {
                if (!offline) {
                  return const SizedBox.shrink();
                }
                return MaterialBanner(
                  backgroundColor: Theme.of(context).colorScheme.tertiaryContainer,
                  leading: Icon(Icons.cloud_off, color: Theme.of(context).colorScheme.tertiary),
                  content: const Text('Offline — Daten werden lokal zwischengespeichert und bei Verbindung synchronisiert.'),
                  actions: [
                    TextButton(
                      onPressed: () => api.syncOutbox(),
                      child: const Text('Jetzt synchronisieren'),
                    ),
                  ],
                );
              },
            ),
          Expanded(
            // Lazy: nur der aktive Tab wird gebaut (vermeidet z. B. Karten-Tile-Downloads beim Start)
            child: _index == tabTrip ? TripPage(trip: _selectedTrip, onDeleted: _loadTrips) : _tabs[_index].$3!(),
          ),
        ],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (i) => setState(() => _index = i),
        destinations: [for (final tab in _tabs) NavigationDestination(icon: Icon(tab.$1), label: tab.$2)],
      ),
    );
  }
}
