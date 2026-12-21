import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';
import '../settings/settings_page.dart';

class HomePage extends StatefulWidget {
  const HomePage({super.key});

  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  Map<String, dynamic>? _data;
  String? _error;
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
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final data = await api.get('/v1/home') as Map<String, dynamic>;
      if (mounted) {
        setState(() {
          _data = data;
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

  static String _fmt(int minorUnits) => (minorUnits / 100).toStringAsFixed(2);

  static String _dates(Map<String, dynamic>? trip) {
    if (trip == null) {
      return '';
    }
    final start = trip['start_date']?.toString();
    final end = trip['end_date']?.toString();
    if (start == null && end == null) {
      return 'Kein Zeitraum';
    }
    return '${start ?? '…'} – ${end ?? '…'}';
  }

  Widget? _tripCard(Map<String, dynamic>? card) {
    if (card == null) {
      return null;
    }
    final trip = card['trip'] as Map<String, dynamic>;
    return Card(
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
      child: ListTile(
        leading: const CircleAvatar(child: Icon(Icons.luggage)),
        title: Text(trip['title']?.toString() ?? 'Reise', style: const TextStyle(fontWeight: FontWeight.w600)),
        subtitle: Text('$_dates(trip) · Rolle: ${card['role'] ?? '-'}'),
      ),
    );
  }

  Widget _section(String title, List<Widget> children, {bool always = false}) {
    if (!always && children.isEmpty) {
      return const SizedBox.shrink();
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(top: 4, bottom: 8),
          child: Text(title, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
        ),
        ...children,
        const SizedBox(height: 20),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_error != null) {
      return Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            const SizedBox(height: 12),
            FilledButton(onPressed: _load, child: const Text('Erneut laden')),
          ],
        ),
      );
    }
    final data = _data!;
    final debts = (data['open_debts'] as List? ?? []).cast<Map<String, dynamic>>();
    final history = (data['history'] as List? ?? []).cast<Map<String, dynamic>>();
    final stats = (data['stats'] as Map<String, dynamic>? ?? {});
    final spentPerCurrency = (stats['spent_per_currency'] as Map? ?? {}).cast<String, dynamic>();

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _section('Aktive Reise', [if (_tripCard(data['active_trip'] as Map<String, dynamic>?) case final w?) w]),
          _section('Nächste Reise', [if (_tripCard(data['next_trip'] as Map<String, dynamic>?) case final w?) w]),
          _section(
            'Offene Schulden',
            debts.isEmpty
                ? [const Text('Keine offenen Schulden.')]
                : [
                    for (final d in debts)
                      Card(
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
                        child: Padding(
                          padding: const EdgeInsets.all(12),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(d['trip_title']?.toString() ?? d['trip_id'].toString(),
                                  style: const TextStyle(fontWeight: FontWeight.bold)),
                              const SizedBox(height: 4),
                              for (final s in (d['settlements'] as List? ?? []))
                                Text(
                                  '${s['from_user']} schuldet ${s['to_user']}: ${_fmt((s['amount'] as num).toInt())} ${stats['default_currency'] ?? ''}',
                                ),
                            ],
                          ),
                        ),
                      ),
                  ],
          ),
          _section(
            'Rückblicke',
            history.isEmpty
                ? [const Text('Noch keine abgeschlossenen Reisen.')]
                : [
                    for (final h in history)
                      Card(
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
                        child: ListTile(
                          leading: const CircleAvatar(child: Icon(Icons.photo_library)),
                          title: Text((h['trip'] as Map)['title']?.toString() ?? 'Reise'),
                          subtitle: Text(
                            '${_dates((h['trip'] as Map).cast<String, dynamic>())} · ${h['media_count']} Medien · ${h['rating_count']} Bewertungen',
                          ),
                        ),
                      ),
                  ],
          ),
          _section(
            'Statistik',
            [
              Card(
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      Chip(label: Text('Reisen: ${stats['trips_total']} (aktiv: ${stats['trips_active']})')),
                      Chip(label: Text('Ausgaben: ${_fmt((stats['spent_default_currency'] as num? ?? 0).toInt())} ${stats['default_currency'] ?? ''}')),
                      for (final e in spentPerCurrency.entries)
                        if (e.key != stats['default_currency'])
                          Chip(label: Text('davon ${e.key}: ${_fmt((e.value as num).toInt())}')),
                      Chip(label: Text('POIs: ${stats['pois_visited']}/${stats['pois_total']}')),
                      Chip(label: Text('Medien: ${stats['media_count']}')),
                      Chip(label: Text('Rezensionen: ${stats['ratings_count']}')),
                    ],
                  ),
                ),
              ),
            ],
            always: true,
          ),
          _section(
            'Einstellungen',
            [
              Card(
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
                child: ListTile(
                  leading: const CircleAvatar(child: Icon(Icons.settings)),
                  title: const Text('Einstellungen öffnen'),
                  trailing: const Icon(Icons.chevron_right),
                  onTap: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => const SettingsPage())),
                ),
              ),
            ],
            always: true,
          ),
        ],
      ),
    );
  }
}
