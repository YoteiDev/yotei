import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';
import 'trip_invite_page.dart';

class TripPage extends StatefulWidget {
  const TripPage({super.key, required this.trip});

  final Map<String, dynamic>? trip;

  @override
  State<TripPage> createState() => _TripPageState();
}

class _TripPageState extends State<TripPage> {
  Map<String, dynamic>? _overview;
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
      if (mounted) {
        setState(() {
          _overview = data;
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
                      Row(
                        children: [
                          Chip(label: Text(_phaseLabels[phase] ?? phase)),
                          const SizedBox(width: 8),
                          if (suggestion != null && suggestion != phase && _phaseOrder.indexOf(suggestion) > _phaseOrder.indexOf(phase))
                            ActionChip(
                              label: Text('Wechseln: ${_phaseLabels[suggestion] ?? suggestion}'),
                              onPressed: () => _changePhase(suggestion),
                            ),
                        ],
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final e in counts.entries)
                _countChip(context, e.key, e.value as int),
            ],
          ),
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
        ],
      ),
    );
  }

  Widget _countChip(BuildContext context, String label, int count) {
    final icons = {
      'poi': Icons.place,
      'stay': Icons.hotel,
      'flight': Icons.flight,
      'itinerary_item': Icons.event,
      'expense': Icons.receipt_long,
      'rating': Icons.star,
    };
    return Chip(
      avatar: Icon(icons[label] ?? Icons.label, size: 18),
      label: Text('$label: $count'),
    );
  }
}
