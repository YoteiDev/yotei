import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:provider/provider.dart';
import 'package:table_calendar/table_calendar.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';

class TimelinePage extends StatefulWidget {
  const TimelinePage({super.key, required this.trip});

  final Map<String, dynamic> trip;

  @override
  State<TimelinePage> createState() => _TimelinePageState();
}

class _TimelinePageState extends State<TimelinePage> {
  List<dynamic> _items = [];
  List<dynamic> _pois = [];
  List<dynamic> _ideas = [];
  bool _loading = true;
  String? _error;
  DateTime _focusedDay = DateTime.now();
  DateTime _selectedDay = DateTime.now();

  String get _tripId => widget.trip['id'].toString();

  List<DateTime> get _days {
    final start = DateTime.tryParse(widget.trip['start_date']?.toString() ?? '');
    final end = DateTime.tryParse(widget.trip['end_date']?.toString() ?? '');
    if (start == null) {
      return [];
    }
    final last = end ?? start.add(const Duration(days: 6));
    return List.generate(last.difference(start).inDays + 1, (i) => start.add(Duration(days: i)));
  }

  @override
  void initState() {
    super.initState();
    if (_days.isNotEmpty) {
      _selectedDay = _days.first;
      _focusedDay = _days.first;
    }
    _load();
  }

  Future<void> _load() async {
    final api = context.read<AuthController>().api!;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final items = await api.get('/v1/trips/$_tripId/itinerary') as List<dynamic>;
      final pois = await api.get('/v1/pois') as List<dynamic>;
      List<dynamic> ideas = [];
      try {
        ideas = await api.get('/v1/ideas') as List<dynamic>;
      } catch (_) {}
      if (mounted) {
        setState(() {
          _items = items;
          _pois = pois.where((p) => (p['trip_ids'] as List? ?? []).contains(_tripId)).toList();
          _ideas = ideas;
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

  List<dynamic> _itemsOn(DateTime day) {
    final key = _fmtDay(day);
    return _items.where((i) {
      final d = i['date']?.toString();
      final end = i['end_date']?.toString();
      return d == key || (end != null && end.compareTo(key) >= 0 && d != null && d.compareTo(key) <= 0);
    }).toList();
  }

  static String _fmtDay(DateTime d) => '${d.year}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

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

  Future<void> _poiOptions(Map<String, dynamic> poi) async {
    final api = context.read<AuthController>().api!;
    final onlyThisTrip = ((poi['trip_ids'] as List? ?? []).length <= 1);
    await showDialog(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(poi['name']?.toString() ?? 'POI'),
        content: const Text('Was soll mit diesem POI passieren? (Ideen bleiben im Ideenspeicher, POIs anderer Reisen bleiben erhalten.)'),
        actions: [
          TextButton(
            onPressed: () async {
              Navigator.of(context).pop();
              final messenger = ScaffoldMessenger.of(context);
              final trips = ((poi['trip_ids'] as List? ?? []).where((t) => t.toString() != _tripId).toList());
              if (await _confirm('Aus Reise entfernen?', 'Der POI bleibt in anderen Reisen/Ideen erhalten, wird hier aber entfernt.')) {
                try {
                  await api.patch('/v1/pois/${poi['id']}', body: {'trip_ids': trips});
                  await _load();
                } on ApiException catch (e) {
                  if (mounted) {
                    messenger.showSnackBar(SnackBar(content: Text(e.detail)));
                  }
                }
              }
            },
            child: const Text('Aus dieser Reise entfernen'),
          ),
          if (onlyThisTrip)
            TextButton(
              onPressed: () async {
                Navigator.of(context).pop();
                final messenger = ScaffoldMessenger.of(context);
                if (await _confirm('POI endgültig löschen?', 'Der POI wird komplett gelöscht. Rückgängig ist das nicht.')) {
                  try {
                    await api.delete('/v1/pois/${poi['id']}');
                    await _load();
                  } on ApiException catch (e) {
                    if (mounted) {
                      messenger.showSnackBar(SnackBar(content: Text(e.detail)));
                    }
                  }
                }
              },
              child: const Text('Endgültig löschen', style: TextStyle(color: Colors.red)),
            ),
          TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Abbrechen')),
        ],
      ),
    );
  }

  Future<void> _addPoiToDay(Map<String, dynamic> poi, DateTime day) async {
    final api = context.read<AuthController>().api!;
    try {
      await api.post('/v1/trips/$_tripId/itinerary', body: {
        'date': _fmtDay(day),
        'title': poi['name']?.toString() ?? 'POI',
        'ref_type': 'poi',
        'ref_id': poi['id'],
      });
      await _load();
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
      }
    }
  }

  Future<void> _editItem(Map<String, dynamic>? item) async {
    final api = context.read<AuthController>().api!;
    final titleController = TextEditingController(text: item?['title']?.toString() ?? '');
    final timeController = TextEditingController(text: item?['time']?.toString() ?? '');
    DateTime? date = item != null ? DateTime.tryParse(item['date']?.toString() ?? '') : _selectedDay;
    DateTime? endDate = item != null && item['end_date'] != null ? DateTime.tryParse(item['end_date'].toString()) : null;
    final isNew = item == null;
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, setDialogState) => AlertDialog(
          title: Text(isNew ? 'Neuer Zeitplan-Eintrag' : 'Eintrag bearbeiten'),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(
                  controller: titleController,
                  decoration: const InputDecoration(labelText: 'Titel *', prefixIcon: Icon(Icons.event)),
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    Expanded(
                      child: OutlinedButton(
                        onPressed: () async {
                          final d = await showDatePicker(
                              context: context, initialDate: date ?? DateTime.now(), firstDate: DateTime(2020), lastDate: DateTime(2100));
                          if (d != null) {
                            setDialogState(() => date = d);
                          }
                        },
                        child: Text(date == null ? 'Starttag' : _fmtDay(date!)),
                      ),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: OutlinedButton(
                        onPressed: () async {
                          final d = await showDatePicker(
                              context: context, initialDate: endDate ?? date ?? DateTime.now(), firstDate: DateTime(2020), lastDate: DateTime(2100));
                          if (d != null) {
                            setDialogState(() => endDate = d);
                          }
                        },
                        child: Text(endDate == null ? 'Endtag (opt.)' : _fmtDay(endDate!)),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: timeController,
                  decoration: const InputDecoration(labelText: 'Uhrzeit (opt., HH:MM)', prefixIcon: Icon(Icons.schedule)),
                  keyboardType: TextInputType.datetime,
                ),
              ],
            ),
          ),
          actions: [
            if (!isNew)
              TextButton(
                onPressed: () async {
                  await api.delete('/v1/itinerary/${item['id']}');
                  if (context.mounted) {
                    Navigator.of(context).pop(false);
                    _load();
                  }
                },
                child: const Text('Löschen', style: TextStyle(color: Colors.red)),
              ),
            TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Abbrechen')),
            FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('Speichern')),
          ],
        ),
      ),
    );
    if (ok != true) {
      return;
    }
    if (titleController.text.trim().isEmpty || date == null) {
      return;
    }
    try {
      final body = {
        'date': _fmtDay(date!),
        if (endDate != null) 'end_date': _fmtDay(endDate!),
        if (timeController.text.trim().isNotEmpty) 'time': timeController.text.trim(),
        'title': titleController.text.trim(),
      };
      if (isNew) {
        await api.post('/v1/trips/$_tripId/itinerary', body: body);
      } else {
        await api.patch('/v1/itinerary/${item['id']}', body: body);
      }
      await _load();
    } on ApiException catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
      }
    }
  }

  Future<void> _addPoiDialog() async {
    final api = context.read<AuthController>().api!;
    await showDialog(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('POI hinzufügen'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            FilledButton.icon(
              onPressed: () {
                Navigator.of(context).pop('new');
              },
              icon: const Icon(Icons.add_location),
              label: const Text('Neuen POI anlegen'),
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: () => Navigator.of(context).pop('ideas'),
              icon: const Icon(Icons.lightbulb),
              label: Text('Aus Ideenliste (${_ideas.length})'),
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: () => Navigator.of(context).pop('old'),
              icon: const Icon(Icons.history),
              label: const Text('Aus früheren Reisen'),
            ),
          ],
        ),
      ),
    ).then((choice) async {
      if (choice == null || !mounted) {
        return;
      }
      if (choice == 'new') {
        final nameController = TextEditingController();
        final cityController = TextEditingController();
        final countryController = TextEditingController(text: widget.trip['country']?.toString() ?? '');
        final ok = await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('Neuer POI'),
            content: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(controller: nameController, decoration: const InputDecoration(labelText: 'Name *')),
                const SizedBox(height: 8),
                TextField(controller: cityController, decoration: const InputDecoration(labelText: 'Stadt')),
                const SizedBox(height: 8),
                TextField(controller: countryController, decoration: const InputDecoration(labelText: 'Land *')),
              ],
            ),
            actions: [
              TextButton(onPressed: () => Navigator.of(context).pop(false), child: const Text('Abbrechen')),
              FilledButton(onPressed: () => Navigator.of(context).pop(true), child: const Text('Anlegen')),
            ],
          ),
        );
        if (ok == true && nameController.text.trim().isNotEmpty) {
          try {
            await api.post('/v1/pois', body: {
              'name': nameController.text.trim(),
              'city': cityController.text.trim(),
              'country': countryController.text.trim().isEmpty ? 'Unbekannt' : countryController.text.trim(),
              'trip_ids': [_tripId],
            });
            await _load();
          } on ApiException catch (e) {
            if (mounted) {
              ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
            }
          }
        }
      } else if (choice == 'ideas') {
        _showPicker('Aus Ideenliste', _ideas, (idea) async {
          try {
            await api.post('/v1/pois/from-idea/${idea['id']}', body: {'trip_ids': [_tripId]});
            await _load();
          } on ApiException catch (e) {
            if (mounted) {
              ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
            }
          }
        });
      } else if (choice == 'old') {
        // alle POIs, die nicht dieser Reise zugeordnet sind (aus alten Reisen)
        final allPois = await api.get('/v1/pois') as List<dynamic>;
        final candidates = allPois.where((p) => !(p['trip_ids'] as List? ?? []).contains(_tripId)).toList();
        _showPicker('Aus früheren Reisen', candidates, (poi) async {
          try {
            await api.patch('/v1/pois/${poi['id']}', body: {
              'trip_ids': [...(poi['trip_ids'] as List? ?? []), _tripId],
            });
            await _load();
          } on ApiException catch (e) {
            if (mounted) {
              ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.detail)));
            }
          }
        });
      }
    });
  }

  void _showPicker(String title, List<dynamic> options, Future<void> Function(Map<String, dynamic>) onPick) {
    showDialog(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title),
        content: SizedBox(
          width: double.maxFinite,
          child: options.isEmpty
              ? const Text('Keine Einträge vorhanden.')
              : ListView.builder(
                  shrinkWrap: true,
                  itemCount: options.length,
                  itemBuilder: (context, i) {
                    final o = options[i] as Map<String, dynamic>;
                    return ListTile(
                      dense: true,
                      title: Text(o['name']?.toString() ?? o['title']?.toString() ?? o['id'].toString()),
                      subtitle: Text(o['city']?.toString() ?? o['url']?.toString() ?? ''),
                      onTap: () {
                        Navigator.of(context).pop();
                        onPick(o);
                      },
                    );
                  },
                ),
        ),
        actions: [TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Schließen'))],
      ),
    );
  }

  List<CircleMarker> _outlines() {
    double radiusFor(Map<String, dynamic> p) {
      final cat = p['category']?.toString() ?? '';
      final details = (p['details'] as Map?)?.cast<String, dynamic>() ?? {};
      if (details['radius_m'] is num) {
        return (details['radius_m'] as num).toDouble();
      }
      if (cat == 'city' || cat == 'town') {
        return 8000;
      }
      if (cat == 'village') {
        return 3000;
      }
      return 1000;
    }

    return [
      for (final p in _pois)
        if (p['latitude'] != null && p['longitude'] != null)
          CircleMarker(
            point: LatLng((p['latitude'] as num).toDouble(), (p['longitude'] as num).toDouble()),
            radius: radiusFor(p as Map<String, dynamic>),
            useRadiusInMeter: true,
            color: Colors.transparent,
            borderColor: Colors.teal,
            borderStrokeWidth: 2,
          ),
    ];
  }

  List<Marker> _markers() {
    return [
      for (final p in _pois)
        if (p['latitude'] != null && p['longitude'] != null)
          Marker(
            point: LatLng((p['latitude'] as num).toDouble(), (p['longitude'] as num).toDouble()),
            width: 32,
            height: 32,
            child: const Icon(Icons.place, color: Colors.red, size: 28),
          ),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final days = _days;
    return Scaffold(
      appBar: AppBar(
        title: Text('Zeitplan: ${widget.trip['title']?.toString() ?? 'Reise'}'),
        actions: [
          IconButton(onPressed: _addPoiDialog, icon: const Icon(Icons.add_location), tooltip: 'POI hinzufügen'),
          IconButton(onPressed: () => _editItem(null), icon: const Icon(Icons.add), tooltip: 'Eintrag hinzufügen'),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: _load,
              child: ListView(
                children: [
                  if (_error != null) Padding(
                    padding: const EdgeInsets.all(8),
                    child: Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
                  ),
                  // POI-Palette (draggable)
                  SizedBox(
                    height: 52,
                    child: ListView(
                      scrollDirection: Axis.horizontal,
                      padding: const EdgeInsets.symmetric(horizontal: 8),
                      children: [
                        for (final p in _pois)
                          Padding(
                            padding: const EdgeInsets.only(right: 8),
                            child: LongPressDraggable<Map<String, dynamic>>(
                              data: p,
                              feedback: Material(
                                color: Colors.transparent,
                                child: Chip(label: Text(p['name']?.toString() ?? 'POI')),
                              ),
                              child: GestureDetector(
                                onTap: () => _poiOptions(p),
                                child: Chip(
                                  avatar: const Icon(Icons.place, size: 16),
                                  label: Text(p['name']?.toString() ?? 'POI'),
                                ),
                              ),
                            ),
                          ),
                      ],
                    ),
                  ),
                  const Divider(height: 1),
                  // Zeitstrahl: breite Tagesspalten
                  if (days.isEmpty)
                    const Padding(
                      padding: EdgeInsets.all(16),
                      child: Text('Kein Zeitraum hinterlegt — Start/Ende der Reise setzen, um den Zeitstrahl zu sehen.'),
                    )
                  else
                    SizedBox(
                      height: 220,
                      child: ListView(
                        scrollDirection: Axis.horizontal,
                        children: [
                          for (final day in days)
                            DragTarget<Map<String, dynamic>>(
                              onAcceptWithDetails: (details) => _addPoiToDay(details.data, day),
                              builder: (context, candidate, rejected) => Container(
                                width: 130,
                                margin: const EdgeInsets.all(4),
                                decoration: BoxDecoration(
                                  borderRadius: BorderRadius.circular(8),
                                  color: candidate.isNotEmpty
                                      ? Theme.of(context).colorScheme.primaryContainer
                                      : Theme.of(context).colorScheme.surfaceContainerHighest,
                                  border: Border.all(
                                    color: candidate.isNotEmpty ? Theme.of(context).colorScheme.primary : Colors.transparent,
                                  ),
                                ),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Padding(
                                      padding: const EdgeInsets.all(6),
                                      child: Text(
                                        '${day.day}.${day.month}.',
                                        style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 12),
                                      ),
                                    ),
                                    Expanded(
                                      child: ListView(
                                        padding: const EdgeInsets.symmetric(horizontal: 4),
                                        children: [
                                          for (final i in _itemsOn(day))
                                            Padding(
                                              padding: const EdgeInsets.only(bottom: 4),
                                              child: InkWell(
                                                onTap: () => _editItem(i as Map<String, dynamic>),
                                                child: Container(
                                                  padding: const EdgeInsets.all(4),
                                                  decoration: BoxDecoration(
                                                    color: Theme.of(context).colorScheme.secondaryContainer,
                                                    borderRadius: BorderRadius.circular(4),
                                                  ),
                                                  child: Text(
                                                    '${i['time'] != null ? '${i['time']} ' : ''}${i['title'] ?? ''}'
                                                    '${i['end_date'] != null && i['end_date'] != i['date'] ? ' (bis ${i['end_date']})' : ''}',
                                                    style: const TextStyle(fontSize: 10),
                                                  ),
                                                ),
                                              ),
                                            ),
                                        ],
                                      ),
                                    ),
                                  ],
                                ),
                              ),
                            ),
                        ],
                      ),
                    ),
                  const Divider(height: 1),
                  // Kartenansicht
                  SizedBox(
                    height: 220,
                    child: FlutterMap(
                      options: MapOptions(
                        initialCenter: _markers().isNotEmpty
                            ? _markers().first.point
                            : const LatLng(51.0, 10.0),
                        initialZoom: _markers().isNotEmpty ? 10 : 4,
                      ),
                      children: [
                        TileLayer(
                          urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
                          userAgentPackageName: 'com.example.yotei',
                        ),
                        CircleLayer(circles: _outlines()),
                        MarkerLayer(markers: _markers()),
                      ],
                    ),
                  ),
                  const Divider(height: 1),
                  // Kalender + Tagesliste
                  TableCalendar(
                    firstDay: DateTime(2020),
                    lastDay: DateTime(2100),
                    focusedDay: _focusedDay,
                    selectedDayPredicate: (d) => isSameDay(d, _selectedDay),
                    calendarFormat: CalendarFormat.month,
                    locale: 'de_DE',
                    onDaySelected: (selected, focused) => setState(() {
                      _selectedDay = selected;
                      _focusedDay = focused;
                    }),
                    eventLoader: (day) => _itemsOn(day),
                    calendarStyle: const CalendarStyle(markerDecoration: BoxDecoration(color: Colors.teal, shape: BoxShape.circle)),
                  ),
                  const Divider(height: 1),
                  Padding(
                    padding: const EdgeInsets.all(8),
                    child: Text(_fmtDay(_selectedDay), style: Theme.of(context).textTheme.titleMedium),
                  ),
                  ..._itemsOn(_selectedDay).map(
                    (i) => ListTile(
                      dense: true,
                      leading: const Icon(Icons.event, size: 20),
                      title: Text('${i['time'] != null ? '${i['time']} ' : ''}${i['title'] ?? ''}'),
                      subtitle: Text(i['end_date'] != null && i['end_date'] != i['date'] ? 'bis ${i['end_date']}' : ''),
                      trailing: const Icon(Icons.chevron_right),
                      onTap: () => _editItem(i as Map<String, dynamic>),
                    ),
                  ),
                  if (_itemsOn(_selectedDay).isEmpty)
                    const Padding(padding: EdgeInsets.all(8), child: Text('Keine Einträge an diesem Tag.')),
                  const SizedBox(height: 24),
                ],
              ),
            ),
    );
  }
}
