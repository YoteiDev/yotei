const placeCategories = <String>{'place', 'city', 'town', 'village'};
const itineraryKinds = <String>['item', 'note', 'open', 'optional'];

String poiKey(Object? id) =>
    (id?.toString() ?? '').replaceFirst(RegExp(r'^poi:'), '');

bool isPlace(Map<String, dynamic> poi) =>
    placeCategories.contains(poi['category']?.toString() ?? 'place');

String entryKind(Map<String, dynamic> item) =>
    item['kind']?.toString() ?? 'item';

DateTime dayOnly(DateTime value) =>
    DateTime(value.year, value.month, value.day);

DateTime addDays(DateTime value, int days) =>
    DateTime(value.year, value.month, value.day + days);

int dayDifference(DateTime from, DateTime to) =>
    DateTime.utc(to.year, to.month, to.day)
        .difference(DateTime.utc(from.year, from.month, from.day))
        .inDays;

DateTime? parseDay(Object? value) {
  final parsed = DateTime.tryParse(value?.toString() ?? '');
  return parsed == null ? null : dayOnly(parsed);
}

String formatDay(DateTime value) =>
    '${value.year}-${value.month.toString().padLeft(2, '0')}-${value.day.toString().padLeft(2, '0')}';

List<DateTime> tripDays(Map<String, dynamic> trip) {
  final start = parseDay(trip['start_date']);
  final end = parseDay(trip['end_date']);
  final first = start ?? dayOnly(DateTime.now());
  var last = end ?? addDays(first, 6);
  if (last.isBefore(first)) {
    last = first;
  }
  final count = dayDifference(first, last) + 1;
  return List.generate(count, (index) => addDays(first, index));
}

bool itemOnDay(Map<String, dynamic> item, DateTime day) {
  final start = parseDay(item['date']);
  if (start == null) {
    return false;
  }
  final end = parseDay(item['end_date']) ?? start;
  final current = dayOnly(day);
  return !current.isBefore(start) && !current.isAfter(end);
}

int? parseMinutes(Object? value) {
  final match =
      RegExp(r'^(\d{2}):(\d{2})$').firstMatch(value?.toString() ?? '');
  if (match == null) {
    return null;
  }
  final hours = int.parse(match.group(1)!);
  final minutes = int.parse(match.group(2)!);
  if (hours > 23 || minutes > 59) {
    return null;
  }
  return hours * 60 + minutes;
}

String formatMinutes(int value) {
  final clamped = value.clamp(0, 1439);
  return '${(clamped ~/ 60).toString().padLeft(2, '0')}:${(clamped % 60).toString().padLeft(2, '0')}';
}

int snapMinutes(int value) => ((value / 15).round() * 15).clamp(0, 1439);

int itemStartMinutes(Map<String, dynamic> item) =>
    parseMinutes(item['time']) ?? 9 * 60;

int itemEndMinutes(Map<String, dynamic> item) {
  final start = itemStartMinutes(item);
  return parseMinutes(item['end_time']) ?? (start + 60).clamp(0, 1439);
}

Map<String, dynamic> moveItemBody(
    Map<String, dynamic> item, DateTime day, int startMinutes) {
  final oldStart = itemStartMinutes(item);
  final oldEnd = itemEndMinutes(item);
  final start = snapMinutes(startMinutes).clamp(0, 1424);
  final delta = start - oldStart;
  final end = (oldEnd + delta).clamp(start + 15, 1439);
  final oldDate = parseDay(item['date']) ?? day;
  final oldEndDate = parseDay(item['end_date']);
  final daySpan = oldEndDate == null ? 0 : dayDifference(oldDate, oldEndDate);
  return {
    'date': formatDay(day),
    'end_date': daySpan == 0 ? null : formatDay(addDays(day, daySpan)),
    'time': formatMinutes(start),
    'end_time': formatMinutes(end),
  };
}

Map<String, dynamic> resizeItemBody(
  Map<String, dynamic> item, {
  int? startMinutes,
  int? endMinutes,
}) {
  final start = itemStartMinutes(item);
  final end = itemEndMinutes(item);
  final body = <String, dynamic>{};
  if (startMinutes != null) {
    body['time'] = formatMinutes(
        snapMinutes(startMinutes).clamp(0, (end - 15).clamp(0, 1424)));
  }
  if (endMinutes != null) {
    final newEnd =
        snapMinutes(endMinutes).clamp((start + 15).clamp(0, 1439), 1439);
    body['end_time'] = formatMinutes(newEnd);
    body['end_date'] = parseDay(item['end_date']) == null ? null : item['date'];
  }
  return body;
}

Map<String, dynamic>? poiForItem(
    Map<String, dynamic> item, List<Map<String, dynamic>> pois) {
  if (item['ref_type']?.toString() != 'poi' || item['ref_id'] == null) {
    return null;
  }
  final key = poiKey(item['ref_id']);
  for (final poi in pois) {
    if (poiKey(poi['id']) == key) {
      return poi;
    }
  }
  return null;
}

String laneForItem(Map<String, dynamic> item, List<Map<String, dynamic>> pois) {
  final poi = poiForItem(item, pois);
  if (poi == null) {
    return 'unassigned';
  }
  if (isPlace(poi)) {
    return poiKey(poi['id']);
  }
  final parent = poi['parent_id'];
  if (parent == null || parent.toString().isEmpty) {
    return 'unassigned';
  }
  return _hasVisibleParent(poi, pois) ? poiKey(parent) : 'unassigned';
}

bool _hasVisibleParent(
    Map<String, dynamic> poi, List<Map<String, dynamic>> pois) {
  final parent = poi['parent_id'];
  if (parent == null || parent.toString().isEmpty) {
    return false;
  }
  final parentKey = poiKey(parent);
  return pois.any(
    (candidate) => isPlace(candidate) && poiKey(candidate['id']) == parentKey,
  );
}

List<Map<String, dynamic>> childPois(
    String? parentId, List<Map<String, dynamic>> pois) {
  if (parentId == null || parentId.toString().isEmpty) {
    return [];
  }
  final key = poiKey(parentId);
  return pois
      .where((poi) => !isPlace(poi) && poiKey(poi['parent_id']) == key)
      .toList();
}

List<Map<String, dynamic>> unassignedPois(List<Map<String, dynamic>> pois) =>
    pois
        .where((poi) => !isPlace(poi) && !_hasVisibleParent(poi, pois))
        .toList();

String kindLabel(String kind) => switch (kind) {
      'note' => 'Notiz',
      'open' => 'Offener Punkt',
      'optional' => 'Optional',
      _ => 'Eintrag',
    };

String categoryLabel(String? category) => switch (category) {
      'place' => 'Ort',
      'city' => 'Stadt',
      'town' => 'Ortschaft',
      'village' => 'Dorf',
      'hotel' => 'Hotel',
      'restaurant' => 'Restaurant',
      'activity' => 'Aktivität',
      'shop' => 'Einkauf',
      'sight' => 'Sehenswürdigkeit',
      _ => 'POI',
    };
