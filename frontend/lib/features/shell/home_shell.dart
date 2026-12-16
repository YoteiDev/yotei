import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';
import '../expenses/expenses_page.dart';
import '../home/home_page.dart';
import '../ideas/ideas_page.dart';
import '../reviews/reviews_page.dart';
import '../settings/settings_page.dart';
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
    _loadTrips();
    _applyStartView();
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
        try {
          final active = await api.get('/v1/trips/active');
          selected = active is Map ? active['id']?.toString() : null;
        } catch (_) {
          selected = null;
        }
        selected ??= trips.isNotEmpty ? trips.first['id'].toString() : null;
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

  Future<void> _createTrip() async {
    final api = context.read<AuthController>().api;
    if (api == null) {
      return;
    }
    final titleController = TextEditingController();
    final formKey = GlobalKey<FormState>();
    final title = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Neue Reise'),
        content: Form(
          key: formKey,
          child: TextFormField(
            controller: titleController,
            autofocus: true,
            decoration: const InputDecoration(labelText: 'Titel', prefixIcon: Icon(Icons.luggage)),
            validator: (v) => (v == null || v.trim().isEmpty) ? 'Titel fehlt' : null,
            onFieldSubmitted: (_) {
              if (formKey.currentState!.validate()) {
                Navigator.of(context).pop(titleController.text.trim());
              }
            },
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Abbrechen')),
          FilledButton(
            onPressed: () {
              if (formKey.currentState!.validate()) {
                Navigator.of(context).pop(titleController.text.trim());
              }
            },
            child: const Text('Anlegen'),
          ),
        ],
      ),
    );
    if (title == null || title.isEmpty || !mounted) {
      return;
    }
    try {
      final trip = await api.post('/v1/trips', body: {'title': title}) as Map<String, dynamic>;
      await _loadTrips();
      if (mounted) {
        await _selectTrip(trip['id']?.toString());
        setState(() => _index = tabTrip);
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
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Flexible(child: Text(selectedTitle, overflow: TextOverflow.ellipsis)),
              const Icon(Icons.arrow_drop_down),
            ],
          ),
        ),
        actions: [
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
      body: IndexedStack(
        index: _index,
        children: [
          const HomePage(),
          TripPage(trip: _selectedTrip),
          const ExpensesPage(),
          const IdeasPage(),
          const ReviewsPage(),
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
