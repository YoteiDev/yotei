import 'package:flutter/material.dart';

import 'timeline_editors.dart';
import 'timeline_models.dart';
import 'trip_planning_controller.dart';

const _hourWidth = 80.0;
const _weekdayLabels = ['Mo', 'Di', 'Mi', 'Do', 'Fr', 'Sa', 'So'];

class ScheduleDragData {
  const ScheduleDragData(this.item);

  final Map<String, dynamic> item;
}

Color entryColor(BuildContext context, Map<String, dynamic> item) {
  final scheme = Theme.of(context).colorScheme;
  return switch (entryKind(item)) {
    'note' => scheme.tertiaryContainer,
    'open' => scheme.errorContainer,
    'optional' => scheme.secondaryContainer,
    _ => scheme.primaryContainer,
  };
}

IconData entryIcon(Map<String, dynamic> item) => switch (entryKind(item)) {
      'note' => Icons.sticky_note_2_outlined,
      'open' => Icons.help_outline,
      'optional' => Icons.help_center_outlined,
      _ => Icons.event,
    };

String entryTimeLabel(Map<String, dynamic> item) {
  final start = parseMinutes(item['time']);
  final end = parseMinutes(item['end_time']);
  if (start == null) {
    return 'Ohne Uhrzeit';
  }
  return end == null
      ? formatMinutes(start)
      : '${formatMinutes(start)}–${formatMinutes(end)}';
}

Future<void> openItineraryEditor(
  BuildContext context,
  TripPlanningController controller,
  Map<String, dynamic>? item, {
  DateTime? initialDay,
}) async {
  final result = await showItineraryEditor(context,
      controller: controller, item: item, initialDay: initialDay);
  if (result == null || !context.mounted) {
    return;
  }
  final success = result.action == PlanningEditorAction.delete
      ? await controller.deleteItem(item!)
      : await controller.saveItem(item, result.itemBody);
  if (!success && context.mounted) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
          content: Text(controller.error ??
              'Der Eintrag konnte nicht gespeichert werden.')),
    );
  }
}

Future<void> openNewPoi(
  BuildContext context,
  TripPlanningController controller, {
  String? parentId,
  String category = 'sight',
  DateTime? initialDay,
  bool allowSchedule = true,
}) async {
  final result = await showPoiEditor(
    context,
    controller: controller,
    initialParentId: parentId,
    initialCategory: category,
    initialDay: initialDay,
    allowSchedule: allowSchedule,
  );
  if (result != null && context.mounted) {
    await handlePoiEditorResult(context, controller, null, result);
  }
}

Future<void> openExistingPoi(BuildContext context,
    TripPlanningController controller, Map<String, dynamic> poi) async {
  final result = await showPoiEditor(context, controller: controller, poi: poi);
  if (result != null && context.mounted) {
    await handlePoiEditorResult(context, controller, poi, result);
  }
}

class CompactTimelineCard extends StatelessWidget {
  const CompactTimelineCard(
      {super.key, required this.controller, required this.onExpand});

  final TripPlanningController controller;
  final VoidCallback onExpand;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: controller,
      builder: (context, _) {
        final days = controller.days;
        return Card(
          clipBehavior: Clip.antiAlias,
          child: Column(
            children: [
              ListTile(
                leading: const Icon(Icons.calendar_view_day),
                title: const Text('Zeitplan'),
                subtitle: Text(
                    '${days.length} Tage · vom Reisebeginn bis zum Reiseende'),
                trailing: IconButton(
                  onPressed: onExpand,
                  tooltip: 'Zeitplan als Vollbild öffnen',
                  icon: const Icon(Icons.open_in_full),
                ),
              ),
              if (controller.loading)
                const LinearProgressIndicator(minHeight: 2),
              SizedBox(
                height: 280,
                child: ListView.builder(
                  scrollDirection: Axis.horizontal,
                  padding: const EdgeInsets.symmetric(horizontal: 12),
                  itemCount: days.length,
                  itemBuilder: (context, index) => _CompactDay(
                    controller: controller,
                    day: days[index],
                    selected:
                        dayOnly(days[index]) == dayOnly(controller.selectedDay),
                  ),
                ),
              ),
              const SizedBox(height: 8),
            ],
          ),
        );
      },
    );
  }
}

class _CompactDay extends StatelessWidget {
  const _CompactDay(
      {required this.controller, required this.day, required this.selected});

  final TripPlanningController controller;
  final DateTime day;
  final bool selected;

  @override
  Widget build(BuildContext context) {
    final items = controller.itemsOn(day);
    final colorScheme = Theme.of(context).colorScheme;
    return Semantics(
      label: 'Tag ${formatDay(day)}, ${items.length} Einträge',
      child: DragTarget<Map<String, dynamic>>(
        onAcceptWithDetails: (details) =>
            controller.addPoiToDay(details.data, day),
        builder: (context, candidates, rejected) => Container(
          width: 250,
          margin: const EdgeInsets.only(right: 10, bottom: 8),
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(
            color: candidates.isNotEmpty
                ? colorScheme.primaryContainer
                : colorScheme.surfaceContainerLow,
            borderRadius: BorderRadius.circular(12),
            border: Border.all(
                color: selected
                    ? colorScheme.primary
                    : colorScheme.outlineVariant),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '${_weekdayLabels[day.weekday - 1]}, ${day.day}.${day.month}.${day.year}',
                style: Theme.of(context)
                    .textTheme
                    .titleSmall
                    ?.copyWith(fontWeight: FontWeight.bold),
              ),
              const SizedBox(height: 8),
              Expanded(
                child: items.isEmpty
                    ? const Center(
                        child: Text(
                          'Keine Einträge\nPOI hierher ziehen',
                          textAlign: TextAlign.center,
                          style: TextStyle(fontStyle: FontStyle.italic),
                        ),
                      )
                    : ListView.separated(
                        itemCount: items.length,
                        separatorBuilder: (context, index) =>
                            const SizedBox(height: 6),
                        itemBuilder: (context, index) => _CompactItem(
                            controller: controller, item: items[index]),
                      ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _CompactItem extends StatelessWidget {
  const _CompactItem({required this.controller, required this.item});

  final TripPlanningController controller;
  final Map<String, dynamic> item;

  @override
  Widget build(BuildContext context) {
    final poi = poiForItem(item, controller.pois);
    return Opacity(
      opacity: item['pending'] == true ? 0.55 : 1,
      child: Semantics(
        button: true,
        label: '${item['title']}, ${entryTimeLabel(item)}. Bearbeiten',
        child: InkWell(
          onTap: () => openItineraryEditor(context, controller, item),
          borderRadius: BorderRadius.circular(8),
          child: Container(
            width: double.infinity,
            padding: const EdgeInsets.all(8),
            decoration: BoxDecoration(
                color: entryColor(context, item),
                borderRadius: BorderRadius.circular(8)),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(entryIcon(item), size: 18),
                const SizedBox(width: 6),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        item['title']?.toString() ?? 'Eintrag',
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontWeight: FontWeight.w600),
                      ),
                      Text(entryTimeLabel(item),
                          style: Theme.of(context).textTheme.bodySmall),
                      if (poi != null)
                        Text(
                          poi['name']?.toString() ?? '',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: Theme.of(context).textTheme.bodySmall,
                        ),
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

class FullscreenSchedulePage extends StatefulWidget {
  const FullscreenSchedulePage({super.key, required this.controller});

  final TripPlanningController controller;

  @override
  State<FullscreenSchedulePage> createState() => _FullscreenSchedulePageState();
}

class _FullscreenSchedulePageState extends State<FullscreenSchedulePage> {
  TripPlanningController get controller => widget.controller;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: controller,
      builder: (context, _) {
        final days = controller.days;
        final places = controller.places;
        return Scaffold(
          appBar: AppBar(
            title: const Text('Zeitplan · Vollbild'),
            actions: [
              IconButton(
                onPressed: () => openItineraryEditor(context, controller, null,
                    initialDay: controller.selectedDay),
                tooltip: 'Eintrag oder Platzhalter hinzufügen',
                icon: const Icon(Icons.event_available),
              ),
              IconButton(
                onPressed: () => openNewPoi(context, controller,
                    category: 'place', allowSchedule: false),
                tooltip: 'Ort hinzufügen',
                icon: const Icon(Icons.location_city),
              ),
              IconButton(
                onPressed: () => openNewPoi(
                  context,
                  controller,
                  initialDay: controller.selectedDay,
                ),
                tooltip: 'POI hinzufügen',
                icon: const Icon(Icons.add_location_alt),
              ),
            ],
          ),
          body: Column(
            children: [
              if (controller.loading)
                const LinearProgressIndicator(minHeight: 2),
              if (controller.error != null)
                MaterialBanner(
                  content: Text(controller.error!),
                  actions: [
                    TextButton(
                        onPressed: controller.load,
                        child: const Text('Erneut laden')),
                  ],
                ),
              SizedBox(
                height: 64,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  padding:
                      const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                  itemCount: days.length,
                  separatorBuilder: (context, index) =>
                      const SizedBox(width: 8),
                  itemBuilder: (context, index) {
                    final day = days[index];
                    final selected =
                        dayOnly(day) == dayOnly(controller.selectedDay);
                    return ChoiceChip(
                      materialTapTargetSize: MaterialTapTargetSize.padded,
                      selected: selected,
                      label: Text(
                          '${_weekdayLabels[day.weekday - 1]} ${day.day}.${day.month}.'),
                      onSelected: (_) => controller.selectedDay = day,
                    );
                  },
                ),
              ),
              Expanded(
                child: ListView(
                  padding: const EdgeInsets.fromLTRB(12, 0, 12, 24),
                  children: [
                    Card(
                      color: Theme.of(context).colorScheme.surfaceContainerLow,
                      child: const Padding(
                        padding: EdgeInsets.all(12),
                        child: Text(
                          'Eintrag antippen: bearbeiten · lange drücken: verschieben · an den Seiten ziehen: Start oder Ende ändern.',
                        ),
                      ),
                    ),
                    const SizedBox(height: 8),
                    for (final place in places)
                      _PlaceLane(
                        key: ValueKey(place['id']),
                        controller: controller,
                        day: controller.selectedDay,
                        laneId: poiKey(place['id']),
                        place: place,
                      ),
                    _PlaceLane(
                      key: const ValueKey('unassigned'),
                      controller: controller,
                      day: controller.selectedDay,
                      laneId: 'unassigned',
                    ),
                    const SizedBox(height: 12),
                    _UnscheduledPois(controller: controller),
                  ],
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}

class _PlaceLane extends StatefulWidget {
  const _PlaceLane({
    super.key,
    required this.controller,
    required this.day,
    required this.laneId,
    this.place,
  });

  final TripPlanningController controller;
  final DateTime day;
  final String laneId;
  final Map<String, dynamic>? place;

  @override
  State<_PlaceLane> createState() => _PlaceLaneState();
}

class _PlaceLaneState extends State<_PlaceLane> {
  final _timelineKey = GlobalKey();
  late final ScrollController _scrollController;

  @override
  void initState() {
    super.initState();
    _scrollController = ScrollController(initialScrollOffset: 6 * _hourWidth);
  }

  @override
  void dispose() {
    _scrollController.dispose();
    super.dispose();
  }

  Future<void> _move(ScheduleDragData data, Offset globalOffset) async {
    final renderObject = _timelineKey.currentContext?.findRenderObject();
    if (renderObject is! RenderBox || !renderObject.attached) {
      return;
    }
    final local = renderObject.globalToLocal(globalOffset);
    final minutes = snapMinutes((local.dx / _hourWidth * 60).round());
    final success = await widget.controller.moveItem(
      data.item,
      widget.day,
      minutes,
      targetLaneId: widget.laneId,
    );
    if (!success && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
            content: Text(widget.controller.error ??
                'Der Eintrag konnte nicht verschoben werden.')),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final place = widget.place;
    final items = widget.controller.itemsForLane(widget.day, widget.laneId);
    final laneHeight =
        items.isEmpty ? 112.0 : (items.length * 72 + 16).toDouble();
    final children = place == null
        ? const []
        : childPois(place['id']?.toString(), widget.controller.pois);
    return Card(
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: [
          ListTile(
            leading: Icon(
                place == null ? Icons.inbox_outlined : Icons.location_city),
            title: Text(place?['name']?.toString() ?? 'Ohne Ort & Platzhalter'),
            subtitle: Text(
              place == null
                  ? '${items.length} Einträge'
                  : '${children.length} untergeordnete POIs · ${items.length} Einträge',
            ),
            trailing: place == null
                ? null
                : Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      IconButton(
                        onPressed: () => openNewPoi(
                          context,
                          widget.controller,
                          parentId: place['id']?.toString(),
                          initialDay: widget.day,
                        ),
                        tooltip: 'Untergeordneten POI hinzufügen',
                        icon: const Icon(Icons.add_location_alt),
                      ),
                      IconButton(
                        onPressed: () =>
                            openExistingPoi(context, widget.controller, place),
                        tooltip: 'Ort bearbeiten',
                        icon: const Icon(Icons.edit_outlined),
                      ),
                    ],
                  ),
          ),
          SingleChildScrollView(
            controller: _scrollController,
            scrollDirection: Axis.horizontal,
            child: SizedBox(
              key: _timelineKey,
              width: 24 * _hourWidth,
              height: laneHeight,
              child: Stack(
                children: [
                  Row(
                    children: [
                      for (var hour = 0; hour < 24; hour++)
                        DragTarget<ScheduleDragData>(
                          onAcceptWithDetails: (details) =>
                              _move(details.data, details.offset),
                          builder: (context, candidates, rejected) => Container(
                            width: _hourWidth,
                            height: laneHeight,
                            decoration: BoxDecoration(
                              color: candidates.isNotEmpty
                                  ? Theme.of(context)
                                      .colorScheme
                                      .primaryContainer
                                  : Colors.transparent,
                              border: Border(
                                left: BorderSide(
                                    color: Theme.of(context)
                                        .colorScheme
                                        .outlineVariant),
                                bottom: BorderSide(
                                    color: Theme.of(context)
                                        .colorScheme
                                        .outlineVariant),
                              ),
                            ),
                            padding: const EdgeInsets.all(4),
                            alignment: Alignment.topLeft,
                            child: Text(
                              '${hour.toString().padLeft(2, '0')}:00',
                              style: Theme.of(context).textTheme.bodySmall,
                            ),
                          ),
                        ),
                    ],
                  ),
                  for (var index = 0; index < items.length; index++)
                    _PositionedScheduleEvent(
                      controller: widget.controller,
                      item: items[index],
                      index: index,
                    ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _PositionedScheduleEvent extends StatelessWidget {
  const _PositionedScheduleEvent(
      {required this.controller, required this.item, required this.index});

  final TripPlanningController controller;
  final Map<String, dynamic> item;
  final int index;

  @override
  Widget build(BuildContext context) {
    final start = itemStartMinutes(item);
    final end = itemEndMinutes(item).clamp((start + 1).clamp(0, 1439), 1439);
    final left = (start / 60 * _hourWidth).clamp(0.0, 24 * _hourWidth - 48);
    final width =
        ((end - start) / 60 * _hourWidth).clamp(48.0, 24 * _hourWidth - left);
    return Positioned(
      left: left,
      top: index * 72 + 4,
      width: width,
      height: 64,
      child: ScheduleEventBlock(
        controller: controller,
        item: item,
      ),
    );
  }
}

class ScheduleEventBlock extends StatefulWidget {
  const ScheduleEventBlock(
      {super.key, required this.controller, required this.item});

  final TripPlanningController controller;
  final Map<String, dynamic> item;

  @override
  State<ScheduleEventBlock> createState() => _ScheduleEventBlockState();
}

class _ScheduleEventBlockState extends State<ScheduleEventBlock> {
  double _dragPixels = 0;

  Future<void> _resize(bool startHandle) async {
    final delta = (_dragPixels / _hourWidth * 60 / 15).round() * 15;
    _dragPixels = 0;
    if (delta == 0) {
      return;
    }
    final success = startHandle
        ? await widget.controller.resizeItem(
            widget.item,
            startMinutes: itemStartMinutes(widget.item) + delta,
          )
        : await widget.controller.resizeItem(
            widget.item,
            endMinutes: itemEndMinutes(widget.item) + delta,
          );
    if (!success && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
            content: Text(widget.controller.error ??
                'Die Dauer konnte nicht geändert werden.')),
      );
    }
  }

  Widget _resizeHandle(bool startHandle) {
    return Semantics(
      label: startHandle ? 'Startzeit ziehen' : 'Endzeit ziehen',
      hint: 'Horizontal ziehen, um den Eintrag zu verkürzen oder zu verlängern',
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onHorizontalDragStart: (_) => _dragPixels = 0,
        onHorizontalDragUpdate: (details) => _dragPixels += details.delta.dx,
        onHorizontalDragEnd: (_) => _resize(startHandle),
        onHorizontalDragCancel: () => _dragPixels = 0,
        child: SizedBox(
          width: 48,
          height: 48,
          child: Icon(
            startHandle ? Icons.chevron_left : Icons.chevron_right,
            size: 20,
            color: Theme.of(context).colorScheme.onSurfaceVariant,
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final item = widget.item;
    return LongPressDraggable<ScheduleDragData>(
      data: ScheduleDragData(item),
      delay: const Duration(milliseconds: 250),
      feedback: Material(
        elevation: 6,
        borderRadius: BorderRadius.circular(8),
        child: Container(
          width: 190,
          padding: const EdgeInsets.all(12),
          color: entryColor(context, item),
          child: Text(item['title']?.toString() ?? 'Eintrag'),
        ),
      ),
      childWhenDragging: Opacity(opacity: 0.25, child: _eventContent(context)),
      child: _eventContent(context),
    );
  }

  Widget _eventContent(BuildContext context) {
    final item = widget.item;
    return Opacity(
      opacity: item['pending'] == true ? 0.55 : 1,
      child: Container(
        decoration: BoxDecoration(
          color: entryColor(context, item),
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: Theme.of(context).colorScheme.outline),
        ),
        child: Stack(
          children: [
            Positioned.fill(
              child: Semantics(
                button: true,
                label: '${item['title']}, ${entryTimeLabel(item)}. Bearbeiten',
                child: InkWell(
                  onTap: () =>
                      openItineraryEditor(context, widget.controller, item),
                  borderRadius: BorderRadius.circular(8),
                  child: Padding(
                    padding:
                        const EdgeInsets.symmetric(horizontal: 20, vertical: 4),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Expanded(
                          child: Text(
                            item['title']?.toString() ?? 'Eintrag',
                            maxLines: 2,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(
                                fontSize: 12, fontWeight: FontWeight.w600),
                          ),
                        ),
                        Text(entryTimeLabel(item),
                            style: const TextStyle(fontSize: 10)),
                      ],
                    ),
                  ),
                ),
              ),
            ),
            Positioned(left: 0, top: 8, child: _resizeHandle(true)),
            Positioned(right: 0, top: 8, child: _resizeHandle(false)),
          ],
        ),
      ),
    );
  }
}

class _UnscheduledPois extends StatelessWidget {
  const _UnscheduledPois({required this.controller});

  final TripPlanningController controller;

  @override
  Widget build(BuildContext context) {
    final scheduled = controller.items
        .where((item) => item['ref_type'] == 'poi' && item['ref_id'] != null)
        .map((item) => poiKey(item['ref_id']))
        .toSet();
    final unscheduled = controller.pois
        .where((poi) => !scheduled.contains(poiKey(poi['id'])))
        .toList();
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('Noch nicht eingeplant',
                style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            if (unscheduled.isEmpty)
              const Text('Alle POIs sind mindestens einmal im Zeitplan.')
            else
              SizedBox(
                height: 94,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  itemCount: unscheduled.length,
                  separatorBuilder: (context, index) =>
                      const SizedBox(width: 8),
                  itemBuilder: (context, index) {
                    final poi = unscheduled[index];
                    return SizedBox(
                      width: 210,
                      child: Card(
                        shape: RoundedRectangleBorder(
                          side: BorderSide(
                              color:
                                  Theme.of(context).colorScheme.outlineVariant),
                          borderRadius: BorderRadius.circular(12),
                        ),
                        child: ListTile(
                          dense: true,
                          leading: Icon(isPlace(poi)
                              ? Icons.location_city
                              : Icons.place_outlined),
                          title: Text(
                            poi['name']?.toString() ?? 'POI',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                          subtitle: Text(isPlace(poi) ? 'Ort' : 'POI'),
                          trailing: IconButton(
                            onPressed: () => controller.addPoiToDay(
                                poi, controller.selectedDay),
                            tooltip: 'Am ausgewählten Tag einplanen',
                            icon: const Icon(Icons.add_circle_outline),
                          ),
                          onTap: () =>
                              openExistingPoi(context, controller, poi),
                        ),
                      ),
                    );
                  },
                ),
              ),
          ],
        ),
      ),
    );
  }
}
