import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';
import 'timeline_page.dart';
import 'trip_invite_page.dart';

class TripPage extends StatefulWidget {
  const TripPage({super.key, required this.trip, this.onDeleted});

  final Map<String, dynamic>? trip;
  final VoidCallback? onDeleted;

  @override
  State<TripPage> createState() => _TripPageState();
}

class _TripPageState extends State<TripPage> {
  Map<String, dynamic>? _overview;
  Map<String, dynamic>? _expenseSummary;
  bool _loading = true;
  String? _error;

  static const _phaseLabels = {
    'planning': 'Planung',
    'pre_trip': 'Vor der Reise',
    'during': 'Unterwegs',
    'pre_return': 'Vor der Rückkehr',
    'history': 'Historie',
  };

  static const _phaseOrder = ['planning', 'pre_trip', 'during', 'pre_return', 'history'];

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant TripPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.trip?['id'] != widget.trip?['id']) {
      _load();
    }
  }

  Future<void> _load() async {
    final api = context.read<AuthController>().api;
    final id = widget.trip?['id']?.toString();
    if (api == null || id == null) {
      setState(() => _loading = false);
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final data = await api.get('/v1/trips/$id/overview') as Map<String, dynamic>;
      Map<String, dynamic>? summary;
      try {
        summary = await api.get('/v1/trips/$id/expenses/summary') as Map<String, dynamic>;
      } catch (_) {
        summary = null;
      }
      if (mounted) {
        setState(() {
          _overview = data;
          _expenseSummary = summary;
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

  Future<void> _deleteTrip() async {
    final api = context.read<AuthController>().api!;
    final id = widget.trip!['id'].toString();
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Reise löschen?'),
        content: Text(
          '„${widget.trip!['title'] ?? 'Reise'}“ wird endgültig gelöscht — inklusive Zeitplan, Ausgaben und Teilnehmer-Zuordnungen. Das kann nicht rückgängig gemacht werden.',
        ),
        actions: [
          TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Abbrechen')),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: Theme.of(context).colorScheme.error),
            onPressed: () => Navigator.of(context).pop(true),
            child: const Text('Endgültig löschen'),
          ),
        ],
      ),
    );
    if (confirmed != true) {
      return;
    }
    try {
      await api.delete('/v1/trips/$id');
      if (mounted) {
        widget.onDeleted?.call();
        Navigator.of(context).pop();
      }
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
      }
    }
  }

  Future<void> _changePhase(String phase) async {
    final api = context.read<AuthController>().api!;
    final id = widget.trip!['id'].toString();
    try {
      await api.post('/v1/trips/$id/phase', body: {'phase': phase});
      await _load();
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
      }
    }
  }

  static String _fmt(int minor) => (minor / 100).toStringAsFixed(2);

  Widget _phaseProgress(BuildContext context, String phase, String? suggestion) {
    final current = _phaseOrder.indexOf(phase);
    final sug = suggestion != null ? _phaseOrder.indexOf(suggestion) : -1;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        LinearProgressIndicator(
          value: (current + 1) / _phaseOrder.length,
          minHeight: 6,
          borderRadius: BorderRadius.circular(3),
        ),
        const SizedBox(height: 6),
        Row(
          children: [
            for (var i = 0; i < _phaseOrder.length; i++) ...[
              Expanded(
                child: Column(
                  children: [
                    Icon(
                      i < current
                          ? Icons.check_circle
                          : i == current
                              ? Icons.radio_button_checked
                              : Icons.radio_button_unchecked,
                      size: 18,
                      color: i <= current ? Theme.of(context).colorScheme.primary : null,
                    ),
                    const SizedBox(height: 2),
                    Text(
                      _phaseLabels[_phaseOrder[i]] ?? _phaseOrder[i],
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        fontSize: 10,
                        fontWeight: i == current ? FontWeight.bold : FontWeight.normal,
                        color: i == current ? Theme.of(context).colorScheme.primary : null,
                      ),
                    ),
                  ],
                ),
              ),
              if (i < _phaseOrder.length - 1)
                Icon(Icons.chevron_right, size: 12, color: Theme.of(context).disabledColor),
            ],
          ],
        ),
        if (sug > current) ...[
          const SizedBox(height: 6),
          ActionChip(
            label: Text('Wechseln: ${_phaseLabels[_phaseOrder[sug]] ?? _phaseOrder[sug]}'),
            onPressed: () => _changePhase(_phaseOrder[sug]),
          ),
        ],
      ],
    );
  }

  Widget _card(BuildContext context, IconData icon, String title, String subtitle, {VoidCallback? onTap}) {
    return Card(
      child: ListTile(
        leading: Icon(icon),
        title: Text(title),
        subtitle: Text(subtitle),
        trailing: onTap != null ? const Icon(Icons.chevron_right) : null,
        onTap: onTap,
      ),
    );
  }

  List<Widget> _phaseCards(BuildContext context, String phase, Map<String, dynamic> counts) {
    int c(String k) => (counts[k] as num?)?.toInt() ?? 0;
    final totals = (_expenseSummary?['totals'] as Map?)?.cast<String, dynamic>() ?? {};
    final budgetText = totals.isEmpty
        ? 'Noch keine Ausgaben'
        : totals.entries.map((e) => '${_fmt((e.value as num).toInt())} ${e.key}').join(' + ');

    switch (phase) {
      case 'planning':
        return [
          _card(context, Icons.event_note, 'Zeitplan', '${c('itinerary_item')} Termine/Einträge', onTap: () {
            Navigator.of(context).push(MaterialPageRoute(builder: (_) => TimelinePage(trip: widget.trip!)));
          }),
          _card(context, Icons.account_balance_wallet, 'Budgetplanung', budgetText, onTap: () {}),
          _card(context, Icons.place, 'Ortsliste', '${c('poi')} Orte', onTap: () {}),
          _card(context, Icons.flight_takeoff, 'Flüge', '${c('flight')} Flüge', onTap: () {}),
          _card(context, Icons.transfer_within_a_station, 'Transite', '${c('itinerary_item')} Transite/Stopps', onTap: () {}),
          _card(context, Icons.dashboard, 'Planungsübersicht', 'Stays: ${c('stay')} · Ausgaben: ${c('expense')} · Bewertungen: ${c('rating')}', onTap: () {}),
        ];
      case 'pre_trip':
        return [
          _card(context, Icons.checklist, 'Packliste & Checkliste', 'Vor der Abreise abhaken', onTap: () {}),
          _card(context, Icons.event, 'Anstehende Termine', '${c('itinerary_item')} Einträge', onTap: () {}),
          _card(context, Icons.account_balance_wallet, 'Budget', budgetText, onTap: () {}),
        ];
      case 'during':
        return [
          _card(context, Icons.today, 'Heute', 'Tagesplan der Reise', onTap: () {}),
          _card(context, Icons.receipt_long, 'Ausgaben unterwegs', budgetText, onTap: () {}),
          _card(context, Icons.place, 'Orte in der Nähe', '${c('poi')} Orte', onTap: () {}),
        ];
      case 'pre_return':
        return [
          _card(context, Icons.receipt_long, 'Ausgaben finalisieren', budgetText, onTap: () {}),
          _card(context, Icons.swap_horiz, 'Abrechnung / Schulden', 'Settlements prüfen', onTap: () {}),
        ];
      case 'history':
        return [
          _card(context, Icons.photo_album, 'Galerie & Rückblick', 'Fotos der Reise', onTap: () {}),
          _card(context, Icons.star, 'Bewertungen', '${c('rating')} Bewertungen', onTap: () {}),
          _card(context, Icons.receipt_long, 'Ausgaben gesamt', budgetText, onTap: () {}),
        ];
      default:
        return [];
    }
  }

  @override
  Widget build(BuildContext context) {
    final trip = widget.trip;
    if (trip == null) {
      return const Center(
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(Icons.luggage, size: 48),
            SizedBox(height: 12),
            Text('Keine Reise ausgewählt — oben im Menü „Neue Reise“ anlegen oder wechseln.'),
          ],
        ),
      );
    }
    if (_loading && _overview == null) {
      return const Center(child: CircularProgressIndicator());
    }
    final ov = _overview?['trip'] as Map<String, dynamic>? ?? trip;
    final phase = ov['phase']?.toString() ?? 'planning';
    final suggestion = _overview?['phase_suggestion']?.toString();
    final counts = (_overview?['counts'] as Map?)?.cast<String, dynamic>() ?? {};
    final participants = (_overview?['participants'] as List? ?? []).cast<Map<String, dynamic>>();
    final imageUrl = ov['image_url']?.toString();

    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (_error != null) Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          Card(
            clipBehavior: Clip.antiAlias,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (imageUrl != null && imageUrl.isNotEmpty)
                  Image.network(imageUrl, height: 140, width: double.infinity, fit: BoxFit.cover),
                Padding(
                  padding: const EdgeInsets.all(12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(ov['title']?.toString() ?? 'Reise', style: Theme.of(context).textTheme.titleLarge),
                      const SizedBox(height: 4),
                      Text('${ov['start_date'] ?? '…'} – ${ov['end_date'] ?? '…'}'),
                      if (ov['description'] != null && ov['description'].toString().isNotEmpty) ...[
                        const SizedBox(height: 4),
                        Text(ov['description'].toString()),
                      ],
                      const SizedBox(height: 8),
                      _phaseProgress(context, phase, suggestion),
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Text(_phaseLabels[phase] ?? phase, style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          ..._phaseCards(context, phase, counts),
          const SizedBox(height: 12),
          Card(
            child: ListTile(
              leading: const Icon(Icons.group_add),
              title: const Text('Teilnehmer & Einladungen'),
              subtitle: Text('${participants.length} Teilnehmer'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () {
                Navigator.of(context).push(MaterialPageRoute(
                  builder: (_) => TripInvitePage(tripId: trip['id'].toString(), tripTitle: ov['title']?.toString() ?? 'Reise'),
                ));
              },
            ),
          ),
          if (phase == 'planning') ...[
            const SizedBox(height: 12),
            Card(
              child: ListTile(
                leading: Icon(Icons.delete_forever, color: Theme.of(context).colorScheme.error),
                title: Text('Reise löschen', style: TextStyle(color: Theme.of(context).colorScheme.error)),
                subtitle: const Text('Nur in der Planungsphase möglich'),
                onTap: _deleteTrip,
              ),
            ),
          ],
        ],
      ),
    );
  }
}
