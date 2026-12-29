import 'dart:convert';

import 'package:flutter/material.dart';

import 'timeline_models.dart';
import 'trip_planning_controller.dart';

enum PlanningEditorAction { save, removeFromTrip, delete }

class PoiEditorResult {
  const PoiEditorResult({
    required this.action,
    required this.poiBody,
    this.itineraryBody,
    this.note,
  });

  final PlanningEditorAction action;
  final Map<String, dynamic> poiBody;
  final Map<String, dynamic>? itineraryBody;
  final String? note;
}

class ItineraryEditorResult {
  const ItineraryEditorResult({required this.action, required this.itemBody});

  final PlanningEditorAction action;
  final Map<String, dynamic> itemBody;
}

Future<PoiEditorResult?> showPoiEditor(
  BuildContext context, {
  required TripPlanningController controller,
  Map<String, dynamic>? poi,
  String? initialParentId,
  String? initialCategory,
  DateTime? initialDay,
  bool allowSchedule = true,
  bool allowDelete = true,
}) {
  return Navigator.of(context).push<PoiEditorResult>(
    MaterialPageRoute(
      fullscreenDialog: true,
      builder: (_) => PoiEditorPage(
        controller: controller,
        poi: poi,
        initialParentId: initialParentId,
        initialCategory: initialCategory,
        initialDay: initialDay,
        allowSchedule: allowSchedule,
        allowDelete: allowDelete,
      ),
    ),
  );
}

Future<ItineraryEditorResult?> showItineraryEditor(
  BuildContext context, {
  required TripPlanningController controller,
  Map<String, dynamic>? item,
  DateTime? initialDay,
}) {
  return Navigator.of(context).push<ItineraryEditorResult>(
    MaterialPageRoute(
      fullscreenDialog: true,
      builder: (_) => ItineraryEditorPage(
          controller: controller, item: item, initialDay: initialDay),
    ),
  );
}

Future<bool> confirmPlanningDelete(
    BuildContext context, String title, String message) async {
  final result = await showDialog<bool>(
    context: context,
    builder: (dialogContext) => AlertDialog(
      title: Text(title),
      content: Text(message),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(dialogContext).pop(false),
          child: const Text('Abbrechen'),
        ),
        FilledButton(
          style: FilledButton.styleFrom(
              backgroundColor: Theme.of(dialogContext).colorScheme.error),
          onPressed: () => Navigator.of(dialogContext).pop(true),
          child: const Text('Ja, entfernen'),
        ),
      ],
    ),
  );
  return result == true;
}

Future<bool> handlePoiEditorResult(
  BuildContext context,
  TripPlanningController controller,
  Map<String, dynamic>? original,
  PoiEditorResult result,
) async {
  var success = false;
  switch (result.action) {
    case PlanningEditorAction.save:
      final saved = await controller.savePoi(original, result.poiBody);
      success = saved != null;
      if (saved != null &&
          result.note != null &&
          result.note!.trim().isNotEmpty) {
        success = await controller.addPoiNote(saved, result.note!.trim());
      }
      final itinerary = result.itineraryBody;
      if (saved != null && itinerary != null) {
        success = await controller.createItem({
          ...itinerary,
          'title': saved['name'] ?? itinerary['title'],
          'ref_type': 'poi',
          'ref_id': saved['id'],
        });
      }
      break;
    case PlanningEditorAction.removeFromTrip:
      if (original != null) {
        success = await controller.removePoiFromTrip(original);
      }
      break;
    case PlanningEditorAction.delete:
      if (original != null) {
        success = await controller.deletePoi(original);
      }
      break;
  }
  if (!success && context.mounted) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
          content: Text(controller.error ??
              'Die Änderung konnte nicht gespeichert werden.')),
    );
  }
  return success;
}

class PoiEditorPage extends StatefulWidget {
  const PoiEditorPage({
    super.key,
    required this.controller,
    required this.allowSchedule,
    required this.allowDelete,
    this.poi,
    this.initialParentId,
    this.initialCategory,
    this.initialDay,
  });

  final TripPlanningController controller;
  final Map<String, dynamic>? poi;
  final String? initialParentId;
  final String? initialCategory;
  final DateTime? initialDay;
  final bool allowSchedule;
  final bool allowDelete;

  @override
  State<PoiEditorPage> createState() => _PoiEditorPageState();
}

class _PoiEditorPageState extends State<PoiEditorPage> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _name;
  late final TextEditingController _city;
  late final TextEditingController _country;
  late final TextEditingController _address;
  late final TextEditingController _latitude;
  late final TextEditingController _longitude;
  late final TextEditingController _link;
  late final TextEditingController _groups;
  late final TextEditingController _details;
  late final TextEditingController _note;
  late String _category;
  String? _parentId;
  late bool _allowUnassigned;
  late bool _visited;
  late bool _schedule;
  String _scheduleKind = 'item';
  late DateTime _date;
  DateTime? _endDate;
  TimeOfDay _startTime = const TimeOfDay(hour: 9, minute: 0);
  TimeOfDay _endTime = const TimeOfDay(hour: 10, minute: 0);
  String? _formError;

  Map<String, dynamic>? get _poi => widget.poi;
  bool get _isPlace => placeCategories.contains(_category);

  @override
  void initState() {
    super.initState();
    final poi = _poi;
    _name = TextEditingController(text: poi?['name']?.toString() ?? '');
    _city = TextEditingController(text: poi?['city']?.toString() ?? '');
    _country = TextEditingController(
        text: poi?['country']?.toString() ??
            widget.controller.trip['country']?.toString() ??
            '');
    _address = TextEditingController(text: poi?['address']?.toString() ?? '');
    _latitude = TextEditingController(text: poi?['latitude']?.toString() ?? '');
    _longitude =
        TextEditingController(text: poi?['longitude']?.toString() ?? '');
    _link = TextEditingController(text: poi?['link']?.toString() ?? '');
    _groups = TextEditingController(
        text: (poi?['group_labels'] as List? ?? []).join(', '));
    final details = poi?['details'] as Map? ?? {};
    _details = TextEditingController(
      text: details.isEmpty
          ? ''
          : const JsonEncoder.withIndent('  ').convert(details),
    );
    _note = TextEditingController();
    _category = poi?['category']?.toString() ??
        widget.initialCategory ??
        (widget.initialParentId == null ? 'place' : 'sight');
    _parentId = _normalizedParent(
        poi?['parent_id']?.toString() ?? widget.initialParentId);
    _allowUnassigned = poi != null &&
        !placeCategories.contains(_category) &&
        _parentId == null;
    _visited = poi?['visited'] == true;
    _schedule =
        widget.allowSchedule && poi == null && widget.initialDay != null;
    _date = dayOnly(widget.initialDay ?? widget.controller.selectedDay);
  }

  String? _normalizedParent(String? id) {
    if (id == null || id.isEmpty) {
      return null;
    }
    for (final place in widget.controller.places) {
      if (poiKey(place['id']) == poiKey(id)) {
        return place['id'].toString();
      }
    }
    return id.startsWith('poi:') ? id : 'poi:$id';
  }

  @override
  void dispose() {
    for (final controller in [
      _name,
      _city,
      _country,
      _address,
      _latitude,
      _longitude,
      _link,
      _groups,
      _details,
      _note
    ]) {
      controller.dispose();
    }
    super.dispose();
  }

  String? _coordinateValidator(String? value, num min, num max) {
    if (value == null || value.trim().isEmpty) {
      return null;
    }
    final parsed = num.tryParse(value.trim());
    if (parsed == null || parsed < min || parsed > max) {
      return 'Wert zwischen $min und $max eingeben.';
    }
    return null;
  }

  String? _detailsValidator(String? value) {
    if (value == null || value.trim().isEmpty) {
      return null;
    }
    try {
      final decoded = jsonDecode(value);
      if (decoded is! Map<String, dynamic>) {
        return 'Details müssen ein JSON-Objekt sein.';
      }
    } on FormatException {
      return 'Ungültiges JSON.';
    }
    return null;
  }

  Future<void> _pickDate(bool end) async {
    final initial = end ? _endDate ?? _date : _date;
    final picked = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: DateTime(2000),
      lastDate: DateTime(2200),
    );
    if (picked != null && mounted) {
      setState(() {
        if (end) {
          _endDate = dayOnly(picked);
        } else {
          _date = dayOnly(picked);
          if (_endDate != null && _endDate!.isBefore(_date)) {
            _endDate = null;
          }
        }
      });
    }
  }

  Future<void> _pickTime(bool end) async {
    final picked = await showTimePicker(
      context: context,
      initialTime: end ? _endTime : _startTime,
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context).copyWith(alwaysUse24HourFormat: true),
        child: child ?? const SizedBox.shrink(),
      ),
    );
    if (picked != null && mounted) {
      setState(() {
        if (end) {
          _endTime = picked;
        } else {
          _startTime = picked;
        }
      });
    }
  }

  int get _startMinutes => _startTime.hour * 60 + _startTime.minute;
  int get _endMinutes => _endTime.hour * 60 + _endTime.minute;

  void _save() {
    if (!(_formKey.currentState?.validate() ?? false)) {
      return;
    }
    if (!_isPlace && _parentId == null && !_allowUnassigned) {
      setState(() => _formError =
          'Bitte einen Ort auswählen oder „Später zuordnen“ aktivieren.');
      return;
    }
    final sameDay = _endDate == null || dayDifference(_date, _endDate!) == 0;
    if (_schedule && sameDay && _endMinutes <= _startMinutes) {
      setState(
          () => _formError = 'Die Endzeit muss nach der Startzeit liegen.');
      return;
    }
    Map<String, dynamic> details = {};
    if (_details.text.trim().isNotEmpty) {
      details = Map<String, dynamic>.from(jsonDecode(_details.text) as Map);
    }
    final body = <String, dynamic>{
      'name': _name.text.trim(),
      'category': _category,
      'country':
          _country.text.trim().isEmpty ? 'Unbekannt' : _country.text.trim(),
      'city': _city.text.trim(),
      'address': _address.text.trim().isEmpty ? null : _address.text.trim(),
      'latitude': _latitude.text.trim().isEmpty
          ? null
          : double.parse(_latitude.text.trim()),
      'longitude': _longitude.text.trim().isEmpty
          ? null
          : double.parse(_longitude.text.trim()),
      'link': _link.text.trim().isEmpty ? null : _link.text.trim(),
      'visited': _visited,
      'parent_id': _isPlace ? null : _parentId,
      'group_labels': _groups.text
          .split(',')
          .map((value) => value.trim())
          .where((value) => value.isNotEmpty)
          .toList(),
      'details': details,
      if (_poi == null) 'trip_ids': [widget.controller.tripId],
    };
    Map<String, dynamic>? itinerary;
    if (_schedule) {
      itinerary = {
        'date': formatDay(_date),
        'end_date': _endDate == null ? null : formatDay(_endDate!),
        'time': formatMinutes(_startMinutes),
        'end_time': formatMinutes(_endMinutes),
        'kind': _scheduleKind,
        'title': _name.text.trim(),
      };
    }
    Navigator.of(context).pop(
      PoiEditorResult(
        action: PlanningEditorAction.save,
        poiBody: body,
        itineraryBody: itinerary,
        note: _note.text.trim().isEmpty ? null : _note.text.trim(),
      ),
    );
  }

  Future<void> _finish(PlanningEditorAction action) async {
    final removing = action == PlanningEditorAction.removeFromTrip;
    final poi = _poi;
    final childCount = poi == null
        ? 0
        : childPois(poi['id']?.toString(), widget.controller.pois).length;
    if (removing && childCount > 0) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
              'Bitte zuerst die untergeordneten POIs einem anderen Ort zuordnen oder entfernen.'),
        ),
      );
      return;
    }
    final confirmed = await confirmPlanningDelete(
      context,
      removing ? 'Aus Reise entfernen?' : 'POI endgültig löschen?',
      removing
          ? 'Der POI bleibt in anderen Reisen und im Ideenspeicher erhalten.'
          : childCount > 0
              ? 'Der POI und seine Zeitplan-Verknüpfungen werden gelöscht. $childCount untergeordnete POIs bleiben ohne Ort erhalten.'
              : 'Der POI und seine Zeitplan-Verknüpfungen werden endgültig entfernt.',
    );
    if (confirmed && mounted) {
      Navigator.of(context)
          .pop(PoiEditorResult(action: action, poiBody: const {}));
    }
  }

  @override
  Widget build(BuildContext context) {
    final poi = _poi;
    final places = widget.controller.places
        .where((place) => poiKey(place['id']) != poiKey(poi?['id']))
        .toList();
    final notes = poi?['notes'] as List? ?? [];
    final photos = poi?['photos'] as List? ?? [];
    final onlyThisTrip = (poi?['trip_ids'] as List? ?? []).length <= 1;
    return Scaffold(
      appBar: AppBar(
        title: Text(poi == null ? 'Neuer POI' : 'POI bearbeiten'),
        actions: [
          IconButton(
              onPressed: _save,
              tooltip: 'POI speichern',
              icon: const Icon(Icons.check)),
        ],
      ),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            TextFormField(
              controller: _name,
              decoration: const InputDecoration(
                  labelText: 'Name *', prefixIcon: Icon(Icons.place)),
              textInputAction: TextInputAction.next,
              validator: (value) => value == null || value.trim().isEmpty
                  ? 'Bitte einen Namen eingeben.'
                  : null,
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<String>(
              value: _category,
              decoration: const InputDecoration(
                  labelText: 'Kategorie', prefixIcon: Icon(Icons.category)),
              items: const [
                'place',
                'city',
                'town',
                'village',
                'hotel',
                'restaurant',
                'activity',
                'shop',
                'sight',
              ]
                  .map((category) => DropdownMenuItem(
                      value: category, child: Text(categoryLabel(category))))
                  .toList(),
              onChanged: (value) => setState(() {
                _category = value ?? 'place';
                if (_isPlace) {
                  _parentId = null;
                }
              }),
            ),
            if (!_isPlace) ...[
              const SizedBox(height: 12),
              DropdownButtonFormField<String?>(
                value: _parentId,
                decoration: const InputDecoration(
                    labelText: 'Übergeordneter Ort',
                    prefixIcon: Icon(Icons.account_tree)),
                items: [
                  const DropdownMenuItem<String?>(
                      value: null, child: Text('Noch kein Ort ausgewählt')),
                  for (final place in places)
                    DropdownMenuItem<String?>(
                      value: place['id'].toString(),
                      child: Text(place['name']?.toString() ?? 'Ort'),
                    ),
                  if (_parentId != null &&
                      places.every(
                        (place) => poiKey(place['id']) != poiKey(_parentId),
                      ))
                    DropdownMenuItem<String?>(
                      value: _parentId,
                      child:
                          const Text('Bisheriger Ort (nicht in dieser Reise)'),
                    ),
                ],
                onChanged: (value) => setState(() => _parentId = value),
              ),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                value: _allowUnassigned,
                title: const Text('Vorerst ohne Ort speichern'),
                subtitle: const Text(
                    'Die Zuordnung kann später in der Ortsliste nachgeholt werden.'),
                onChanged: (value) => setState(() => _allowUnassigned = value),
              ),
            ],
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: TextFormField(
                      controller: _city,
                      decoration: const InputDecoration(labelText: 'Stadt')),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: TextFormField(
                      controller: _country,
                      decoration: const InputDecoration(labelText: 'Land')),
                ),
              ],
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _address,
              decoration: const InputDecoration(
                  labelText: 'Adresse',
                  prefixIcon: Icon(Icons.location_on_outlined)),
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: TextFormField(
                    controller: _latitude,
                    decoration: const InputDecoration(labelText: 'Breitengrad'),
                    keyboardType: const TextInputType.numberWithOptions(
                        decimal: true, signed: true),
                    validator: (value) => _coordinateValidator(value, -90, 90),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: TextFormField(
                    controller: _longitude,
                    decoration: const InputDecoration(labelText: 'Längengrad'),
                    keyboardType: const TextInputType.numberWithOptions(
                        decimal: true, signed: true),
                    validator: (value) =>
                        _coordinateValidator(value, -180, 180),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _link,
              decoration: const InputDecoration(
                  labelText: 'Link', prefixIcon: Icon(Icons.link)),
              keyboardType: TextInputType.url,
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _groups,
              decoration: const InputDecoration(
                  labelText: 'Gruppen (durch Kommas getrennt)',
                  prefixIcon: Icon(Icons.label_outline)),
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _details,
              decoration: const InputDecoration(
                labelText: 'Zusätzliche Details (JSON)',
                alignLabelWithHint: true,
                border: OutlineInputBorder(),
              ),
              minLines: 3,
              maxLines: 6,
              validator: _detailsValidator,
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              value: _visited,
              title: const Text('Bereits besucht'),
              onChanged: (value) => setState(() => _visited = value),
            ),
            if (photos.isNotEmpty) ...[
              Text('Fotos', style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: 8),
              SizedBox(
                height: 110,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  itemCount: photos.length,
                  separatorBuilder: (context, index) =>
                      const SizedBox(width: 8),
                  itemBuilder: (context, index) => ClipRRect(
                    borderRadius: BorderRadius.circular(8),
                    child: Image.network(
                      photos[index].toString(),
                      width: 110,
                      height: 110,
                      fit: BoxFit.cover,
                      errorBuilder: (context, error, stackTrace) =>
                          const SizedBox(
                        width: 110,
                        height: 110,
                        child: Icon(Icons.broken_image, size: 40),
                      ),
                    ),
                  ),
                ),
              ),
            ],
            if (poi != null) ...[
              const SizedBox(height: 16),
              Text('Notizen', style: Theme.of(context).textTheme.titleMedium),
              for (final note in notes)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: const Icon(Icons.note_outlined),
                  title: Text((note as Map)['text']?.toString() ?? ''),
                  subtitle: Text((note['created_at'] ?? '').toString()),
                ),
              TextField(
                controller: _note,
                decoration: const InputDecoration(
                    labelText: 'Neue Notiz',
                    prefixIcon: Icon(Icons.add_comment_outlined)),
                minLines: 1,
                maxLines: 3,
              ),
            ],
            if (widget.allowSchedule && poi == null) ...[
              const SizedBox(height: 8),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                value: _schedule,
                title: const Text('Direkt zum Zeitplan hinzufügen'),
                onChanged: (value) => setState(() => _schedule = value),
              ),
              if (_schedule)
                Card(
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      children: [
                        DropdownButtonFormField<String>(
                          value: _scheduleKind,
                          decoration: const InputDecoration(
                              labelText: 'Art des Eintrags'),
                          items: const [
                            DropdownMenuItem(
                                value: 'item', child: Text('Fester Eintrag')),
                            DropdownMenuItem(
                                value: 'optional', child: Text('Optional')),
                          ],
                          onChanged: (value) =>
                              setState(() => _scheduleKind = value ?? 'item'),
                        ),
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: const Icon(Icons.event),
                          title: Text('Start: ${formatDay(_date)}'),
                          onTap: () => _pickDate(false),
                        ),
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          leading: const Icon(Icons.event_available),
                          title: Text(
                              'Ende: ${_endDate == null ? 'am Starttag' : formatDay(_endDate!)}'),
                          trailing: IconButton(
                            tooltip: 'Enddatum entfernen',
                            onPressed: () => setState(() => _endDate = null),
                            icon: const Icon(Icons.clear),
                          ),
                          onTap: () => _pickDate(true),
                        ),
                        Row(
                          children: [
                            Expanded(
                                child: Text(
                                    'Start: ${_startTime.format(context)}')),
                            Expanded(
                                child:
                                    Text('Ende: ${_endTime.format(context)}')),
                          ],
                        ),
                        Row(
                          children: [
                            Expanded(
                              child: OutlinedButton.icon(
                                onPressed: () => _pickTime(false),
                                icon: const Icon(Icons.schedule),
                                label: const Text('Startzeit'),
                              ),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: OutlinedButton.icon(
                                onPressed: () => _pickTime(true),
                                icon: const Icon(Icons.schedule),
                                label: const Text('Endzeit'),
                              ),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ),
                ),
            ],
            if (_formError != null)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 12),
                child: Text(_formError!,
                    style:
                        TextStyle(color: Theme.of(context).colorScheme.error)),
              ),
            const SizedBox(height: 16),
            FilledButton.icon(
              onPressed: _save,
              icon: const Icon(Icons.check),
              label: const Text('Speichern'),
            ),
            if (poi != null && widget.allowDelete) ...[
              const SizedBox(height: 8),
              OutlinedButton.icon(
                onPressed: () => _finish(PlanningEditorAction.removeFromTrip),
                icon: const Icon(Icons.remove_circle_outline),
                label: const Text('Aus dieser Reise entfernen'),
              ),
              if (onlyThisTrip)
                TextButton.icon(
                  onPressed: () => _finish(PlanningEditorAction.delete),
                  icon: Icon(Icons.delete_forever,
                      color: Theme.of(context).colorScheme.error),
                  label: Text('Endgültig löschen',
                      style: TextStyle(
                          color: Theme.of(context).colorScheme.error)),
                ),
            ],
            const SizedBox(height: 32),
          ],
        ),
      ),
    );
  }
}

class ItineraryEditorPage extends StatefulWidget {
  const ItineraryEditorPage(
      {super.key, required this.controller, this.item, this.initialDay});

  final TripPlanningController controller;
  final Map<String, dynamic>? item;
  final DateTime? initialDay;

  @override
  State<ItineraryEditorPage> createState() => _ItineraryEditorPageState();
}

class _ItineraryEditorPageState extends State<ItineraryEditorPage> {
  final _formKey = GlobalKey<FormState>();
  late final TextEditingController _title;
  late final TextEditingController _notes;
  late String _kind;
  String? _poiId;
  late DateTime _date;
  DateTime? _endDate;
  late TimeOfDay _startTime;
  late TimeOfDay _endTime;
  late bool _hasStartTime;
  late bool _hasEndTime;
  String? _formError;

  @override
  void initState() {
    super.initState();
    final item = widget.item;
    _title = TextEditingController(text: item?['title']?.toString() ?? '');
    _notes = TextEditingController(text: item?['notes']?.toString() ?? '');
    _kind = item == null ? 'item' : entryKind(item);
    final poi = item == null ? null : poiForItem(item, widget.controller.pois);
    _poiId = poi?['id']?.toString();
    _date = dayOnly(parseDay(item?['date']) ??
        widget.initialDay ??
        widget.controller.selectedDay);
    _endDate = parseDay(item?['end_date']);
    final start = parseMinutes(item?['time']);
    final end = parseMinutes(item?['end_time']);
    _startTime =
        TimeOfDay(hour: (start ?? 540) ~/ 60, minute: (start ?? 540) % 60);
    _endTime = TimeOfDay(hour: (end ?? 600) ~/ 60, minute: (end ?? 600) % 60);
    _hasStartTime = item == null || start != null;
    _hasEndTime = item == null || end != null;
  }

  @override
  void dispose() {
    _title.dispose();
    _notes.dispose();
    super.dispose();
  }

  Map<String, dynamic>? get _selectedPoi => widget.controller.poiById(_poiId);
  int get _startMinutes => _startTime.hour * 60 + _startTime.minute;
  int get _endMinutes => _endTime.hour * 60 + _endTime.minute;

  Future<void> _pickDate(bool end) async {
    final picked = await showDatePicker(
      context: context,
      initialDate: end ? _endDate ?? _date : _date,
      firstDate: DateTime(2000),
      lastDate: DateTime(2200),
    );
    if (picked != null && mounted) {
      setState(() {
        if (end) {
          _endDate = dayOnly(picked);
        } else {
          _date = dayOnly(picked);
        }
      });
    }
  }

  Future<void> _pickTime(bool end) async {
    final picked = await showTimePicker(
      context: context,
      initialTime: end ? _endTime : _startTime,
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context).copyWith(alwaysUse24HourFormat: true),
        child: child ?? const SizedBox.shrink(),
      ),
    );
    if (picked != null && mounted) {
      setState(() {
        if (end) {
          _endTime = picked;
          _hasEndTime = true;
        } else {
          _startTime = picked;
          _hasStartTime = true;
        }
      });
    }
  }

  Future<void> _editSelectedPoi() async {
    final poi = _selectedPoi;
    if (poi == null) {
      return;
    }
    final result = await showPoiEditor(
      context,
      controller: widget.controller,
      poi: poi,
      allowSchedule: false,
      allowDelete: false,
    );
    if (result != null && mounted) {
      await handlePoiEditorResult(context, widget.controller, poi, result);
      if (mounted) {
        setState(() {});
      }
    }
  }

  void _save() {
    if (!(_formKey.currentState?.validate() ?? false)) {
      return;
    }
    final usesPoi = _kind == 'item' || _kind == 'optional';
    final selectedPoi = _selectedPoi;
    final originalRefType = widget.item?['ref_type']?.toString();
    final preserveOriginalRef = _kind == 'item' &&
        selectedPoi == null &&
        originalRefType != null &&
        originalRefType != 'poi';
    if (_kind == 'optional' && selectedPoi == null) {
      setState(() => _formError =
          'Bitte für einen optionalen Eintrag einen POI auswählen.');
      return;
    }
    if (_endDate != null && _endDate!.isBefore(_date)) {
      setState(() =>
          _formError = 'Das Enddatum darf nicht vor dem Startdatum liegen.');
      return;
    }
    final sameDay = _endDate == null || dayDifference(_date, _endDate!) == 0;
    if (_hasStartTime &&
        _hasEndTime &&
        sameDay &&
        _endMinutes <= _startMinutes) {
      setState(
          () => _formError = 'Die Endzeit muss nach der Startzeit liegen.');
      return;
    }
    Navigator.of(context).pop(
      ItineraryEditorResult(
        action: PlanningEditorAction.save,
        itemBody: {
          'title': _title.text.trim(),
          'kind': _kind,
          'date': formatDay(_date),
          'end_date': _endDate == null ? null : formatDay(_endDate!),
          'time': _hasStartTime ? formatMinutes(_startMinutes) : null,
          'end_time': _hasEndTime ? formatMinutes(_endMinutes) : null,
          'notes': _notes.text.trim().isEmpty ? null : _notes.text.trim(),
          'ref_type': usesPoi && selectedPoi != null
              ? 'poi'
              : (preserveOriginalRef ? originalRefType : null),
          'ref_id': usesPoi && selectedPoi != null
              ? selectedPoi['id']
              : (preserveOriginalRef ? (widget.item?['ref_id']) : null),
        },
      ),
    );
  }

  Future<void> _delete() async {
    final item = widget.item;
    if (item == null) {
      return;
    }
    final confirmed = await confirmPlanningDelete(
      context,
      'Eintrag löschen?',
      'Der Zeitplan-Eintrag wird entfernt. Der verknüpfte POI bleibt erhalten.',
    );
    if (confirmed && mounted) {
      Navigator.of(context).pop(const ItineraryEditorResult(
          action: PlanningEditorAction.delete, itemBody: {}));
    }
  }

  @override
  Widget build(BuildContext context) {
    final usesPoi = _kind == 'item' || _kind == 'optional';
    final selectedPoi = _selectedPoi;
    return Scaffold(
      appBar: AppBar(
        title: Text(widget.item == null
            ? 'Neuer Zeitplan-Eintrag'
            : 'Eintrag bearbeiten'),
        actions: [
          IconButton(
              onPressed: _save,
              tooltip: 'Eintrag speichern',
              icon: const Icon(Icons.check))
        ],
      ),
      body: Form(
        key: _formKey,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            DropdownButtonFormField<String>(
              value: _kind,
              decoration: const InputDecoration(
                  labelText: 'Art', prefixIcon: Icon(Icons.category)),
              items: itineraryKinds
                  .map((kind) => DropdownMenuItem(
                      value: kind, child: Text(kindLabel(kind))))
                  .toList(),
              onChanged: (value) => setState(() => _kind = value ?? 'item'),
            ),
            const SizedBox(height: 12),
            TextFormField(
              controller: _title,
              decoration: const InputDecoration(
                  labelText: 'Titel *', prefixIcon: Icon(Icons.edit)),
              validator: (value) => value == null || value.trim().isEmpty
                  ? 'Bitte einen Titel eingeben.'
                  : null,
            ),
            if (usesPoi) ...[
              const SizedBox(height: 12),
              DropdownButtonFormField<String?>(
                value: _poiId,
                decoration: const InputDecoration(
                    labelText: 'Verknüpfter POI',
                    prefixIcon: Icon(Icons.place_outlined)),
                items: [
                  const DropdownMenuItem<String?>(
                      value: null, child: Text('Kein POI')),
                  for (final poi in widget.controller.pois)
                    DropdownMenuItem<String?>(
                      value: poi['id'].toString(),
                      child: Text(
                          '${poi['name'] ?? 'POI'} · ${categoryLabel(poi['category']?.toString())}'),
                    ),
                ],
                onChanged: (value) {
                  final oldName = _selectedPoi?['name']?.toString();
                  setState(() {
                    _poiId = value;
                    if (_title.text.isEmpty || _title.text == oldName) {
                      _title.text = widget.controller
                              .poiById(value)?['name']
                              ?.toString() ??
                          '';
                    }
                  });
                },
              ),
              if (selectedPoi != null)
                Card(
                  child: Column(
                    children: [
                      ListTile(
                        leading: Icon(isPlace(selectedPoi)
                            ? Icons.location_city
                            : Icons.place),
                        title: Text(selectedPoi['name']?.toString() ?? 'POI'),
                        subtitle: Text(
                          [
                            categoryLabel(selectedPoi['category']?.toString()),
                            selectedPoi['city'],
                            selectedPoi['address'],
                          ]
                              .where((value) =>
                                  value != null && value.toString().isNotEmpty)
                              .join(' · '),
                        ),
                      ),
                      if (!isPlace(selectedPoi) &&
                          selectedPoi['parent_id'] == null)
                        const Padding(
                          padding: EdgeInsets.symmetric(horizontal: 16),
                          child: Text(
                              'Dieser POI ist noch keinem Ort zugeordnet.'),
                        ),
                      Align(
                        alignment: Alignment.centerRight,
                        child: TextButton.icon(
                          onPressed: _editSelectedPoi,
                          icon: const Icon(Icons.edit_location_alt),
                          label: const Text('Alle POI-Details bearbeiten'),
                        ),
                      ),
                    ],
                  ),
                ),
              if (usesPoi &&
                  selectedPoi == null &&
                  widget.item?['ref_type'] != null)
                ListTile(
                  leading: const Icon(Icons.link),
                  title: const Text('Bestehende Verknüpfung'),
                  subtitle: Text(
                      '${widget.item?['ref_type']}: ${widget.item?['ref_id']}'),
                ),
            ],
            const SizedBox(height: 16),
            Text('Zeitraum', style: Theme.of(context).textTheme.titleMedium),
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.event),
              title: Text('Starttag: ${formatDay(_date)}'),
              onTap: () => _pickDate(false),
            ),
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.event_available),
              title: Text(
                  'Endtag: ${_endDate == null ? 'am Starttag' : formatDay(_endDate!)}'),
              trailing: IconButton(
                tooltip: 'Enddatum entfernen',
                onPressed: () => setState(() => _endDate = null),
                icon: const Icon(Icons.clear),
              ),
              onTap: () => _pickDate(true),
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              value: _hasStartTime,
              title: Text(_hasStartTime
                  ? 'Startzeit: ${_startTime.format(context)}'
                  : 'Startzeit hinzufügen'),
              onChanged: (value) => setState(() => _hasStartTime = value),
            ),
            if (_hasStartTime)
              Align(
                alignment: Alignment.centerLeft,
                child: OutlinedButton.icon(
                  onPressed: () => _pickTime(false),
                  icon: const Icon(Icons.schedule),
                  label: const Text('Startzeit ändern'),
                ),
              ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              value: _hasEndTime,
              title: Text(_hasEndTime
                  ? 'Endzeit: ${_endTime.format(context)}'
                  : 'Endzeit hinzufügen'),
              onChanged: (value) => setState(() => _hasEndTime = value),
            ),
            if (_hasEndTime)
              Align(
                alignment: Alignment.centerLeft,
                child: OutlinedButton.icon(
                  onPressed: () => _pickTime(true),
                  icon: const Icon(Icons.schedule),
                  label: const Text('Endzeit ändern'),
                ),
              ),
            const SizedBox(height: 12),
            TextField(
              controller: _notes,
              decoration: const InputDecoration(
                labelText: 'Notizen',
                alignLabelWithHint: true,
                border: OutlineInputBorder(),
              ),
              minLines: 3,
              maxLines: 6,
            ),
            if (_formError != null)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 12),
                child: Text(_formError!,
                    style:
                        TextStyle(color: Theme.of(context).colorScheme.error)),
              ),
            const SizedBox(height: 16),
            FilledButton.icon(
                onPressed: _save,
                icon: const Icon(Icons.check),
                label: const Text('Speichern')),
            if (widget.item != null)
              TextButton.icon(
                onPressed: _delete,
                icon: Icon(Icons.delete_outline,
                    color: Theme.of(context).colorScheme.error),
                label: Text('Eintrag löschen',
                    style:
                        TextStyle(color: Theme.of(context).colorScheme.error)),
              ),
          ],
        ),
      ),
    );
  }
}
