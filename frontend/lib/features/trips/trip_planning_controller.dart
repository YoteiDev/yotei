import 'package:flutter/foundation.dart';

import '../../core/api_client.dart';
import 'timeline_models.dart';

class TripPlanningController extends ChangeNotifier {
  TripPlanningController({
    required this.trip,
    required this.api,
    List<Map<String, dynamic>> initialItems = const [],
    List<Map<String, dynamic>> initialPois = const [],
  }) {
    _items = initialItems;
    _pois = initialPois;
    final days = this.days;
    _selectedDay = days.first;
    load();
  }

  final Map<String, dynamic> trip;
  final ApiClient? api;

  List<Map<String, dynamic>> _items = [];
  List<Map<String, dynamic>> _pois = [];
  List<Map<String, dynamic>> _ideas = [];
  bool _loading = true;
  String? _error;
  late DateTime _selectedDay;
  bool _disposed = false;

  List<Map<String, dynamic>> get items => _items;
  List<Map<String, dynamic>> get pois => _pois;
  List<Map<String, dynamic>> get ideas => _ideas;
  bool get loading => _loading;
  String? get error => _error;
  DateTime get selectedDay => _selectedDay;
  String get tripId => trip['id'].toString();
  List<DateTime> get days => tripDays(trip);
  List<Map<String, dynamic>> get places => _pois.where(isPlace).toList()
    ..sort((a, b) => (a['name'] ?? '')
        .toString()
        .toLowerCase()
        .compareTo((b['name'] ?? '').toString().toLowerCase()));

  set selectedDay(DateTime value) {
    _selectedDay = dayOnly(value);
    _notify();
  }

  void _notify() {
    if (!_disposed) {
      notifyListeners();
    }
  }

  static List<Map<String, dynamic>> _maps(Object? value) =>
      (value as List? ?? [])
          .whereType<Map>()
          .map((entry) => Map<String, dynamic>.from(entry))
          .toList();

  Future<void> load() async {
    final client = api;
    if (client == null) {
      _loading = false;
      _error = 'Keine API-Verbindung verfügbar.';
      _notify();
      return;
    }
    _loading = true;
    _error = null;
    _notify();
    try {
      final itemResult = await client.get('/v1/trips/$tripId/itinerary');
      final poiResult = await client.get('/v1/pois');
      List<Map<String, dynamic>> ideaResult = [];
      try {
        ideaResult = _maps(await client.get('/v1/ideas'));
      } on ApiException {
        ideaResult = [];
      }
      if (_disposed) {
        return;
      }
      _items = _maps(itemResult);
      _pois = _maps(poiResult)
          .where((poi) => (poi['trip_ids'] as List? ?? []).contains(tripId))
          .toList();
      _ideas = ideaResult;
      final days = this.days;
      if (!days.any((day) => dayOnly(day) == dayOnly(_selectedDay))) {
        _selectedDay = days.first;
      }
    } on ApiException catch (error) {
      _error = error.detail;
    } finally {
      _loading = false;
      _notify();
    }
  }

  Future<bool> _perform(Future<Object?> Function() action,
      {void Function(Object? result)? onSuccess}) async {
    final client = api;
    if (client == null) {
      return false;
    }
    try {
      final result = await action();
      onSuccess?.call(result);
      await load();
      return true;
    } on ApiException catch (error) {
      if (error.statusCode == 0) {
        await load();
      }
      _error = error.detail;
      _notify();
      return false;
    }
  }

  List<Map<String, dynamic>> itemsOn(DateTime day) =>
      _items.where((item) => itemOnDay(item, day)).toList()
        ..sort((a, b) {
          final byStart = itemStartMinutes(a).compareTo(itemStartMinutes(b));
          return byStart != 0
              ? byStart
              : (a['position'] as num? ?? 0)
                  .compareTo(b['position'] as num? ?? 0);
        });

  List<Map<String, dynamic>> itemsForLane(DateTime day, String laneId) =>
      itemsOn(day).where((item) => laneForItem(item, _pois) == laneId).toList();

  Map<String, dynamic>? poiById(Object? id) {
    final key = poiKey(id);
    for (final poi in _pois) {
      if (poiKey(poi['id']) == key) {
        return poi;
      }
    }
    return null;
  }

  Future<bool> createItem(Map<String, dynamic> body) =>
      _perform(() => api!.post('/v1/trips/$tripId/itinerary', body: body));

  Future<bool> updateItem(
          Map<String, dynamic> item, Map<String, dynamic> body) =>
      _perform(() => api!.patch('/v1/itinerary/${item['id']}', body: body));

  Future<bool> saveItem(
          Map<String, dynamic>? item, Map<String, dynamic> body) =>
      item == null ? createItem(body) : updateItem(item, body);

  Future<bool> deleteItem(Map<String, dynamic> item) =>
      _perform(() => api!.delete('/v1/itinerary/${item['id']}'));

  Future<Map<String, dynamic>?> savePoi(
      Map<String, dynamic>? poi, Map<String, dynamic> body) async {
    Map<String, dynamic>? saved;
    final success = await _perform(
      () => poi == null
          ? api!.post('/v1/pois', body: body)
          : api!.patch('/v1/pois/${poi['id']}', body: body),
      onSuccess: (result) =>
          saved = result is Map ? Map<String, dynamic>.from(result) : null,
    );
    return success ? saved : null;
  }

  Future<bool> deletePoi(Map<String, dynamic> poi) =>
      _perform(() => api!.delete('/v1/pois/${poi['id']}'));

  Future<bool> addPoiNote(Map<String, dynamic> poi, String text) => _perform(
      () => api!.post('/v1/pois/${poi['id']}/notes', body: {'text': text}));

  Future<bool> removePoiFromTrip(Map<String, dynamic> poi) async {
    if (isPlace(poi) && childPois(poi['id']?.toString(), _pois).isNotEmpty) {
      _error =
          'Bitte zuerst die untergeordneten POIs einem anderen Ort zuordnen oder entfernen.';
      _notify();
      return false;
    }
    final remaining = (poi['trip_ids'] as List? ?? [])
        .where((id) => id.toString() != tripId)
        .toList();
    return _perform(() async {
      final linkedItems = _items.where(
        (item) =>
            item['ref_type'] == 'poi' &&
            poiKey(item['ref_id']) == poiKey(poi['id']),
      );
      for (final item in linkedItems) {
        await api!.delete('/v1/itinerary/${item['id']}');
      }
      return api!.patch('/v1/pois/${poi['id']}', body: {'trip_ids': remaining});
    });
  }

  Future<bool> addExistingPoi(Map<String, dynamic> poi) {
    final tripIds = <String>{
      ...(poi['trip_ids'] as List? ?? []).map((id) => id.toString()),
      tripId
    }.toList();
    return _perform(
        () => api!.patch('/v1/pois/${poi['id']}', body: {'trip_ids': tripIds}));
  }

  Future<Map<String, dynamic>?> createPoiFromIdea(
      Map<String, dynamic> idea, Map<String, dynamic> body) async {
    Map<String, dynamic>? created;
    final success = await _perform(
      () => api!.post('/v1/pois/from-idea/${idea['id']}', body: body),
      onSuccess: (result) =>
          created = result is Map ? Map<String, dynamic>.from(result) : null,
    );
    return success ? created : null;
  }

  Future<bool> addPoiToDay(
    Map<String, dynamic> poi,
    DateTime day, {
    String kind = 'item',
    int startMinutes = 9 * 60,
  }) {
    return createItem({
      'date': formatDay(day),
      'time': formatMinutes(startMinutes),
      'end_time': formatMinutes((startMinutes + 60).clamp(0, 1439)),
      'title': poi['name']?.toString() ?? 'POI',
      'kind': kind,
      'ref_type': 'poi',
      'ref_id': poi['id'],
    });
  }

  Future<bool> moveItem(
    Map<String, dynamic> item,
    DateTime day,
    int startMinutes, {
    String? targetLaneId,
  }) async {
    final poi = poiForItem(item, _pois);
    if (targetLaneId != null && poi != null && !isPlace(poi)) {
      final currentLane = laneForItem(item, _pois);
      if (currentLane != targetLaneId) {
        final parentId =
            targetLaneId == 'unassigned' ? null : poiById(targetLaneId)?['id'];
        if (targetLaneId != 'unassigned' && parentId == null) {
          return false;
        }
        final assigned = await savePoi(poi, {'parent_id': parentId});
        if (assigned == null) {
          return false;
        }
      }
    }
    return updateItem(item, moveItemBody(item, day, startMinutes));
  }

  Future<bool> resizeItem(Map<String, dynamic> item,
          {int? startMinutes, int? endMinutes}) =>
      updateItem(
          item,
          resizeItemBody(item,
              startMinutes: startMinutes, endMinutes: endMinutes));

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
