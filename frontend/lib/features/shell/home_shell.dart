import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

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

  @override
  void initState() {
    super.initState();
    _loadTrips();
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

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthController>();
    return Scaffold(
      appBar: AppBar(
        title: DropdownButton<String>(
          value: _selectedTripId,
          underline: const SizedBox.shrink(),
          hint: const Text('Reise wählen'),
          items: _trips
              .map(
                (t) => DropdownMenuItem<String>(
                  value: t['id'].toString(),
                  child: Text(t['title']?.toString() ?? t['id'].toString()),
                ),
              )
              .toList(),
          onChanged: (value) => setState(() => _selectedTripId = value),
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
