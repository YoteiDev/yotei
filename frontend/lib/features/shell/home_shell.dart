import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';
import '../expenses/expenses_page.dart';
import '../home/home_page.dart';
import '../ideas/ideas_page.dart';
import '../reviews/reviews_page.dart';
import '../settings/settings_page.dart';

class HomeShell extends StatefulWidget {
  const HomeShell({super.key});

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _index = 0;
  List<dynamic> _trips = [];
  String? _selectedTripId;

  static const _tabs = [
    (Icons.luggage, 'Reise', HomePage.new),
    (Icons.lightbulb, 'Ideen', IdeasPage.new),
    (Icons.receipt_long, 'Ausgaben', ExpensesPage.new),
    (Icons.rate_review, 'Rezensionen', ReviewsPage.new),
  ];

  static const _homeTabs = ['home', 'ideas', 'expenses', 'reviews'];

  @override
  void initState() {
    super.initState();
    _loadTrips();
    _loadPrefs();
  }

  Future<void> _loadPrefs() async {
    final api = context.read<AuthController>().api;
    if (api == null) {
      return;
    }
    try {
      final prefs = await api.get('/v1/auth/me/prefs') as Map<String, dynamic>;
      final tab = prefs['home_tab']?.toString();
      final idx = _homeTabs.indexOf(tab ?? '');
      if (idx >= 0 && mounted) {
        setState(() => _index = idx);
      }
    } catch (_) {
      // default tab stays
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
        setState(() => _selectedTripId = trip['id']?.toString());
      }
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    final selectedValid = _trips.any((t) => t['id'].toString() == _selectedTripId);
    final selectedTitle = selectedValid
        ? (_trips.firstWhere((t) => t['id'].toString() == _selectedTripId)['title']?.toString() ?? 'Reise')
        : 'Reise wählen';
    return Scaffold(
      appBar: AppBar(
        title: PopupMenuButton<String>(
          onSelected: (value) {
            if (value == _newTripValue) {
              _createTrip();
            } else {
              setState(() => _selectedTripId = value);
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
        children: [for (final tab in _tabs) tab.$3()],
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (i) => setState(() => _index = i),
        destinations: [for (final tab in _tabs) NavigationDestination(icon: Icon(tab.$1), label: tab.$2)],
      ),
    );
  }
}
