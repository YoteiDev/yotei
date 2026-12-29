import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../core/api_client.dart';
import '../../core/auth_controller.dart';
import 'timeline_editors.dart';
import 'timeline_map.dart';
import 'timeline_models.dart';
import 'timeline_schedule.dart';
import 'trip_planning_controller.dart';

class TimelinePage extends StatefulWidget {
  const TimelinePage({super.key, required this.trip});

  final Map<String, dynamic> trip;

  @override
  State<TimelinePage> createState() => _TimelinePageState();
}

class _TimelinePageState extends State<TimelinePage> {
  late TripPlanningController _controller;

  @override
  void initState() {
    super.initState();
    _controller = TripPlanningController(
      trip: widget.trip,
      api: context.read<AuthController>().api,
    );
  }

  @override
  void didUpdateWidget(covariant TimelinePage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.trip['id'] != widget.trip['id']) {
      _controller.dispose();
      _controller = TripPlanningController(
        trip: widget.trip,
        api: context.read<AuthController>().api,
      );
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _openFullscreenSchedule() {
    Navigator.of(context).push(
      MaterialPageRoute(
          builder: (_) => FullscreenSchedulePage(controller: _controller)),
    );
  }

  void _openFullscreenMap() {
    Navigator.of(context).push(
      MaterialPageRoute(builder: (_) => TripMapPage(controller: _controller)),
    );
  }

  Future<void> _showAddOptions() async {
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.event_available),
              title: const Text('Eintrag oder Platzhalter'),
              subtitle: const Text(
                  'Fester Eintrag, Notiz, offener Punkt oder optionaler POI'),
              onTap: () async {
                Navigator.of(sheetContext).pop();
                await openItineraryEditor(context, _controller, null,
                    initialDay: _controller.selectedDay);
              },
            ),
            ListTile(
              leading: const Icon(Icons.add_location_alt),
              title: const Text('Neuer POI'),
              subtitle: const Text('Hotel, Restaurant, Aktivität und mehr'),
              onTap: () async {
                Navigator.of(sheetContext).pop();
                await openNewPoi(context, _controller,
                    initialDay: _controller.selectedDay);
              },
            ),
            ListTile(
              leading: const Icon(Icons.location_city),
              title: const Text('Neuer Ort'),
              subtitle: const Text(
                  'Stadt oder Region als Wrapper für untergeordnete POIs'),
              onTap: () async {
                Navigator.of(sheetContext).pop();
                await openNewPoi(context, _controller,
                    category: 'place', allowSchedule: false);
              },
            ),
            ListTile(
              leading: const Icon(Icons.lightbulb_outline),
              title: const Text('POI aus Ideen'),
              onTap: () async {
                Navigator.of(sheetContext).pop();
                await _pickIdea();
              },
            ),
            ListTile(
              leading: const Icon(Icons.history),
              title: const Text('POI aus früheren Reisen'),
              onTap: () async {
                Navigator.of(sheetContext).pop();
                await _pickExistingPoi();
              },
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _showPicker(
    String title,
    List<Map<String, dynamic>> options,
    Future<void> Function(Map<String, dynamic> value) onPick,
  ) async {
    final selected = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text(title),
        content: SizedBox(
          width: double.maxFinite,
          child: options.isEmpty
              ? const Text('Keine Einträge vorhanden.')
              : ListView.builder(
                  shrinkWrap: true,
                  itemCount: options.length,
                  itemBuilder: (context, index) {
                    final option = options[index];
                    return ListTile(
                      title: Text(option['name']?.toString() ??
                          option['title']?.toString() ??
                          option['id'].toString()),
                      subtitle: Text(option['city']?.toString() ??
                          option['url']?.toString() ??
                          ''),
                      onTap: () => Navigator.of(dialogContext).pop(option),
                    );
                  },
                ),
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(),
              child: const Text('Abbrechen')),
        ],
      ),
    );
    if (selected != null && mounted) {
      await onPick(selected);
    }
  }

  Future<void> _pickIdea() async {
    final ideas = _controller.ideas
        .where((idea) => idea['status'] != 'assigned')
        .toList();
    await _showPicker('Aus Ideenliste', ideas, (idea) async {
      final body = await showDialog<Map<String, dynamic>>(
        context: context,
        builder: (_) => _IdeaImportDialog(controller: _controller),
      );
      if (body == null || !mounted) {
        return;
      }
      final created = await _controller.createPoiFromIdea(idea, body);
      if (created != null && mounted) {
        await openExistingPoi(context, _controller, created);
      }
    });
  }

  Future<void> _pickExistingPoi() async {
    final api = context.read<AuthController>().api;
    if (api == null) {
      return;
    }
    try {
      final result = await api.get('/v1/pois');
      final all = (result as List? ?? [])
          .whereType<Map>()
          .map((poi) => Map<String, dynamic>.from(poi))
          .toList();
      final candidates = all
          .where((poi) =>
              !(poi['trip_ids'] as List? ?? []).contains(_controller.tripId))
          .toList();
      if (!mounted) {
        return;
      }
      await _showPicker('Aus früheren Reisen', candidates, (poi) async {
        final success = await _controller.addExistingPoi(poi);
        if (success && mounted && !isPlace(poi)) {
          await openExistingPoi(context, _controller, poi);
        }
      });
    } on ApiException catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(error.detail)));
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _controller,
      builder: (context, _) => Scaffold(
        appBar: AppBar(
          title: Text(
              'Reiseplanung: ${widget.trip['title']?.toString() ?? 'Reise'}'),
          actions: [
            IconButton(
                onPressed: _controller.load,
                tooltip: 'Neu laden',
                icon: const Icon(Icons.refresh)),
          ],
        ),
        floatingActionButton: FloatingActionButton(
          onPressed: _showAddOptions,
          tooltip: 'Eintrag, POI oder Ort hinzufügen',
          child: const Icon(Icons.add),
        ),
        body: _controller.loading &&
                _controller.pois.isEmpty &&
                _controller.items.isEmpty
            ? const Center(child: CircularProgressIndicator())
            : RefreshIndicator(
                onRefresh: _controller.load,
                child: ListView(
                  padding: const EdgeInsets.fromLTRB(12, 12, 12, 96),
                  children: [
                    if (_controller.error != null)
                      Card(
                        color: Theme.of(context).colorScheme.errorContainer,
                        child: ListTile(
                          leading: const Icon(Icons.cloud_off_outlined),
                          title: Text(_controller.error!),
                          trailing: TextButton(
                              onPressed: _controller.load,
                              child: const Text('Erneut versuchen')),
                        ),
                      ),
                    if (widget.trip['start_date'] == null)
                      const Card(
                        child: Padding(
                          padding: EdgeInsets.all(12),
                          child: Text(
                            'Kein Reisezeitraum hinterlegt. Bis dahin werden die nächsten sieben Tage angezeigt.',
                          ),
                        ),
                      ),
                    TripMapCard(
                        controller: _controller, onExpand: _openFullscreenMap),
                    const SizedBox(height: 12),
                    CompactTimelineCard(
                        controller: _controller,
                        onExpand: _openFullscreenSchedule),
                    const SizedBox(height: 12),
                    _PlaceHierarchy(controller: _controller),
                  ],
                ),
              ),
      ),
    );
  }
}

class _PlaceHierarchy extends StatelessWidget {
  const _PlaceHierarchy({required this.controller});

  final TripPlanningController controller;

  @override
  Widget build(BuildContext context) {
    final places = controller.places;
    final unassigned = unassignedPois(controller.pois);
    return Card(
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: [
          ListTile(
            leading: const Icon(Icons.account_tree_outlined),
            title: const Text('Orte & POIs'),
            subtitle: Text(
                '${places.length} Orte · ${controller.pois.length - places.length} untergeordnete/unzugeordnete POIs'),
            trailing: IconButton(
              onPressed: () => openNewPoi(context, controller,
                  category: 'place', allowSchedule: false),
              tooltip: 'Ort hinzufügen',
              icon: const Icon(Icons.add_business),
            ),
          ),
          const Divider(height: 1),
          for (final place in places)
            LongPressDraggable<Map<String, dynamic>>(
              data: place,
              feedback: Material(
                  child: Chip(label: Text(place['name']?.toString() ?? 'Ort'))),
              child: ExpansionTile(
                leading: const Icon(Icons.location_city),
                title: Text(place['name']?.toString() ?? 'Ort'),
                subtitle: Text(
                  [
                    place['city'],
                    place['country'],
                    '${childPois(place['id']?.toString(), controller.pois).length} POIs',
                  ]
                      .where((value) =>
                          value != null && value.toString().isNotEmpty)
                      .join(' · '),
                ),
                children: [
                  Padding(
                    padding: const EdgeInsets.only(left: 16),
                    child: ListTile(
                      leading: const Icon(Icons.add_location_alt),
                      title: const Text('Untergeordneten POI hinzufügen'),
                      onTap: () => openNewPoi(
                        context,
                        controller,
                        parentId: place['id']?.toString(),
                        initialDay: controller.selectedDay,
                      ),
                    ),
                  ),
                  for (final poi
                      in childPois(place['id']?.toString(), controller.pois))
                    Padding(
                      padding: const EdgeInsets.only(left: 16),
                      child: _PoiTile(controller: controller, poi: poi),
                    ),
                  Padding(
                    padding: const EdgeInsets.only(left: 16),
                    child: _PoiTile(
                        controller: controller, poi: place, isPlaceTile: true),
                  ),
                ],
              ),
            ),
          ExpansionTile(
            initiallyExpanded: unassigned.isNotEmpty,
            leading: Icon(Icons.inbox_outlined,
                color: Theme.of(context).colorScheme.error),
            title: const Text('Ohne Ort in dieser Reise'),
            subtitle: Text(
                '${unassigned.length} POIs · Zuordnung hier oder beim Bearbeiten nachholen'),
            children: [
              for (final poi in unassigned)
                _PoiTile(controller: controller, poi: poi),
              if (unassigned.isEmpty)
                const ListTile(
                    title: Text('Alle POIs sind einem Ort zugeordnet.')),
            ],
          ),
        ],
      ),
    );
  }
}

class _PoiTile extends StatelessWidget {
  const _PoiTile(
      {required this.controller, required this.poi, this.isPlaceTile = false});

  final TripPlanningController controller;
  final Map<String, dynamic> poi;
  final bool isPlaceTile;

  Future<void> _remove(BuildContext context) async {
    final confirmed = await confirmPlanningDelete(
      context,
      'Aus Reise entfernen?',
      'Der POI und seine Einträge in dieser Reise werden entfernt. Andere Reisen und Ideen bleiben erhalten.',
    );
    if (confirmed && context.mounted) {
      final success = await controller.removePoiFromTrip(poi);
      if (!success && context.mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
              content: Text(
                  controller.error ?? 'Der POI konnte nicht entfernt werden.')),
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheduleCount = controller.items
        .where((item) =>
            item['ref_type'] == 'poi' &&
            poiKey(item['ref_id']) == poiKey(poi['id']))
        .length;
    return LongPressDraggable<Map<String, dynamic>>(
      data: poi,
      feedback: Material(
        child: Chip(
          avatar: const Icon(Icons.place, size: 16),
          label: Text(poi['name']?.toString() ?? 'POI'),
        ),
      ),
      child: ListTile(
        leading:
            Icon(isPlace(poi) ? Icons.location_city : Icons.place_outlined),
        title: Text(poi['name']?.toString() ?? 'POI'),
        subtitle: Text(
          '${isPlaceTile ? 'Ort selbst' : categoryLabel(poi['category']?.toString())} · $scheduleCount Einträge · lange drücken zum Ziehen',
        ),
        trailing: PopupMenuButton<String>(
          tooltip: 'POI-Aktionen',
          onSelected: (action) async {
            switch (action) {
              case 'schedule':
                await controller.addPoiToDay(poi, controller.selectedDay);
              case 'edit':
                await openExistingPoi(context, controller, poi);
              case 'remove':
                await _remove(context);
            }
          },
          itemBuilder: (context) => [
            const PopupMenuItem(
                value: 'schedule',
                child: Text('Am ausgewählten Tag einplanen')),
            const PopupMenuItem(value: 'edit', child: Text('Bearbeiten')),
            const PopupMenuItem(
                value: 'remove', child: Text('Aus Reise entfernen')),
          ],
        ),
        onTap: () => openExistingPoi(context, controller, poi),
      ),
    );
  }
}

class _IdeaImportDialog extends StatefulWidget {
  const _IdeaImportDialog({required this.controller});

  final TripPlanningController controller;

  @override
  State<_IdeaImportDialog> createState() => _IdeaImportDialogState();
}

class _IdeaImportDialogState extends State<_IdeaImportDialog> {
  String _category = 'sight';
  String? _parentId;
  bool _allowUnassigned = false;

  @override
  Widget build(BuildContext context) {
    final isPlace = placeCategories.contains(_category);
    return AlertDialog(
      title: const Text('Idee als POI übernehmen'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          DropdownButtonFormField<String>(
            value: _category,
            decoration: const InputDecoration(labelText: 'Kategorie'),
            items: const [
              'place',
              'city',
              'hotel',
              'restaurant',
              'activity',
              'shop',
              'sight'
            ]
                .map((category) => DropdownMenuItem(
                    value: category, child: Text(categoryLabel(category))))
                .toList(),
            onChanged: (value) => setState(() {
              _category = value ?? 'sight';
              if (placeCategories.contains(_category)) {
                _parentId = null;
              }
            }),
          ),
          if (!isPlace)
            DropdownButtonFormField<String?>(
              value: _parentId,
              decoration:
                  const InputDecoration(labelText: 'Übergeordneter Ort'),
              items: [
                const DropdownMenuItem<String?>(
                    value: null, child: Text('Ort auswählen')),
                for (final place in widget.controller.places)
                  DropdownMenuItem<String?>(
                    value: place['id'].toString(),
                    child: Text(place['name']?.toString() ?? 'Ort'),
                  ),
              ],
              onChanged: (value) => setState(() => _parentId = value),
            ),
          if (!isPlace)
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              value: _allowUnassigned,
              title: const Text('Vorerst ohne Ort speichern'),
              onChanged: (value) =>
                  setState(() => _allowUnassigned = value ?? false),
            ),
        ],
      ),
      actions: [
        TextButton(
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('Abbrechen')),
        FilledButton(
          onPressed: () {
            if (!isPlace && _parentId == null && !_allowUnassigned) {
              ScaffoldMessenger.of(context).showSnackBar(
                const SnackBar(
                    content: Text(
                        'Bitte einen Ort auswählen oder die spätere Zuordnung aktivieren.')),
              );
              return;
            }
            Navigator.of(context).pop({
              'category': _category,
              'parent_id': isPlace ? null : _parentId,
              'trip_ids': [widget.controller.tripId],
            });
          },
          child: const Text('Übernehmen'),
        ),
      ],
    );
  }
}
