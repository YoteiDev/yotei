import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';

import 'timeline_models.dart';
import 'timeline_schedule.dart';
import 'trip_planning_controller.dart';

const _fallbackPoint = LatLng(51.0, 10.0);

double? _coordinate(Object? value) {
  if (value is num) {
    return value.toDouble();
  }
  return double.tryParse(value?.toString() ?? '');
}

LatLng? _point(Map<String, dynamic> poi) {
  final latitude = _coordinate(poi['latitude']);
  final longitude = _coordinate(poi['longitude']);
  if (latitude == null ||
      longitude == null ||
      latitude < -90 ||
      latitude > 90 ||
      longitude < -180 ||
      longitude > 180) {
    return null;
  }
  return LatLng(latitude, longitude);
}

List<Map<String, dynamic>> _mappedPois(List<Map<String, dynamic>> pois) =>
    pois.where((poi) => _point(poi) != null).toList();

CameraFit _fitAll(List<Map<String, dynamic>> pois,
    {double padding = 40, double maxZoom = 15}) {
  final points = pois.map(_point).whereType<LatLng>().toList();
  return CameraFit.coordinates(
    coordinates: points.isEmpty ? [_fallbackPoint] : points,
    maxZoom: points.isEmpty ? 4 : maxZoom,
    padding: EdgeInsets.all(padding),
  );
}

List<Marker> _markers(
  List<Map<String, dynamic>> pois, {
  void Function(Map<String, dynamic> poi)? onTap,
}) {
  return [
    for (final poi in pois)
      if (_point(poi) case final point?)
        Marker(
          point: point,
          width: 40,
          height: 40,
          child: Semantics(
            button: onTap != null,
            label: poi['name']?.toString() ?? 'POI',
            child: GestureDetector(
              onTap: onTap == null ? null : () => onTap(poi),
              child: Icon(
                isPlace(poi) ? Icons.location_city : Icons.place,
                color: isPlace(poi) ? Colors.teal : Colors.red,
                size: 34,
              ),
            ),
          ),
        ),
  ];
}

Widget _tileLayer() => TileLayer(
      urlTemplate: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png',
      userAgentPackageName: 'app.yotei',
    );

class TripMapCard extends StatelessWidget {
  const TripMapCard(
      {super.key, required this.controller, required this.onExpand});

  final TripPlanningController controller;
  final VoidCallback onExpand;

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: controller,
      builder: (context, _) {
        final mapped = _mappedPois(controller.pois);
        final unmapped =
            controller.pois.where((poi) => _point(poi) == null).toList();
        return Card(
          clipBehavior: Clip.antiAlias,
          child: Column(
            children: [
              ListTile(
                leading: const Icon(Icons.map_outlined),
                title: const Text('Kartenübersicht'),
                subtitle: Text(
                    '${mapped.length} von ${controller.pois.length} POIs mit Koordinaten'),
                trailing: IconButton(
                  onPressed: onExpand,
                  tooltip: 'Interaktive Karte als Vollbild öffnen',
                  icon: const Icon(Icons.open_in_full),
                ),
              ),
              SizedBox(
                height: 200,
                child: Stack(
                  children: [
                    Positioned.fill(
                      child: IgnorePointer(
                        child: FlutterMap(
                          key: ValueKey(
                            mapped
                                .map(
                                  (poi) =>
                                      '${poi['id']}:${poi['latitude']}:${poi['longitude']}',
                                )
                                .join(','),
                          ),
                          options: MapOptions(
                              initialCameraFit:
                                  _fitAll(mapped, padding: 28, maxZoom: 14)),
                          children: [
                            _tileLayer(),
                            MarkerLayer(markers: _markers(mapped)),
                          ],
                        ),
                      ),
                    ),
                    if (mapped.isEmpty)
                      const Center(
                        child: Card(
                          child: Padding(
                            padding: EdgeInsets.all(12),
                            child: Text('Noch keine POIs mit Koordinaten'),
                          ),
                        ),
                      ),
                    Positioned(
                      right: 8,
                      bottom: 8,
                      child: IconButton.filled(
                        onPressed: onExpand,
                        tooltip: 'Karte vergrößern',
                        icon: const Icon(Icons.open_in_full),
                      ),
                    ),
                  ],
                ),
              ),
              if (unmapped.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
                  child: Text(
                    'Ohne Koordinaten: ${unmapped.map((poi) => poi['name']).join(', ')}',
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ),
            ],
          ),
        );
      },
    );
  }
}

class TripMapPage extends StatefulWidget {
  const TripMapPage({super.key, required this.controller});

  final TripPlanningController controller;

  @override
  State<TripMapPage> createState() => _TripMapPageState();
}

class _TripMapPageState extends State<TripMapPage> {
  final _mapController = MapController();

  TripPlanningController get controller => widget.controller;

  void _fit(List<Map<String, dynamic>> mapped) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) {
        _mapController.fitCamera(_fitAll(mapped, padding: 56, maxZoom: 16));
      }
    });
  }

  Future<void> _showPoi(Map<String, dynamic> poi) async {
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(20),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(poi['name']?.toString() ?? 'POI',
                  style: Theme.of(context).textTheme.headlineSmall),
              const SizedBox(height: 8),
              Text(categoryLabel(poi['category']?.toString())),
              if (poi['address'] != null) Text(poi['address'].toString()),
              if (poi['city'] != null) Text(poi['city'].toString()),
              if (poi['link'] != null) Text(poi['link'].toString()),
              const SizedBox(height: 16),
              FilledButton.icon(
                onPressed: () async {
                  Navigator.of(sheetContext).pop();
                  await openExistingPoi(context, controller, poi);
                },
                icon: const Icon(Icons.edit_outlined),
                label: const Text('POI bearbeiten'),
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: controller,
      builder: (context, _) {
        final mapped = _mappedPois(controller.pois);
        final fitKey = mapped
            .map((poi) => '${poi['id']}:${poi['latitude']}:${poi['longitude']}')
            .join(',');
        return Scaffold(
          appBar: AppBar(
            title: const Text('Karte · Vollbild'),
            actions: [
              IconButton(
                onPressed: () => _fit(mapped),
                tooltip: 'Alle POIs einpassen',
                icon: const Icon(Icons.fit_screen),
              ),
            ],
          ),
          body: Semantics(
            label:
                'Interaktive Karte mit ${mapped.length} POIs. Zoomen und verschieben mit Touch-Gesten.',
            child: FlutterMap(
              key: ValueKey(fitKey),
              mapController: _mapController,
              options: MapOptions(
                initialCameraFit: _fitAll(mapped, padding: 56, maxZoom: 16),
                onMapReady: () => _fit(mapped),
              ),
              children: [
                _tileLayer(),
                MarkerLayer(markers: _markers(mapped, onTap: _showPoi)),
              ],
            ),
          ),
        );
      },
    );
  }
}
