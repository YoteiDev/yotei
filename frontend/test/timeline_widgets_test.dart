import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:yotei/features/trips/timeline_schedule.dart';
import 'package:yotei/features/trips/trip_planning_controller.dart';

TripPlanningController _controller() {
  return TripPlanningController(
    trip: {
      'id': 'trip:1',
      'title': 'Testreise',
      'start_date': '2026-07-01',
      'end_date': '2026-07-03',
    },
    api: null,
    initialPois: [
      {
        'id': 'poi:place-1',
        'name': 'Rom',
        'category': 'city',
        'trip_ids': ['trip:1'],
      },
      {
        'id': 'poi:child-1',
        'name': 'Colosseum',
        'category': 'sight',
        'parent_id': 'poi:place-1',
        'trip_ids': ['trip:1'],
      },
    ],
    initialItems: [
      {
        'id': 'itinerary_item:1',
        'date': '2026-07-01',
        'time': '09:00',
        'end_time': '10:30',
        'title': 'Colosseum',
        'kind': 'item',
        'ref_type': 'poi',
        'ref_id': 'child-1',
      },
    ],
  );
}

void main() {
  test('place removal is blocked while children are assigned', () async {
    final controller = _controller();
    final place = controller.places.single;
    expect(await controller.removePoiFromTrip(place), isFalse);
    expect(controller.error, contains('untergeordneten POIs'));
    controller.dispose();
  });

  testWidgets('compact timeline expands and opens item and POI editors',
      (tester) async {
    final controller = _controller();
    var expanded = false;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: CompactTimelineCard(
            controller: controller,
            onExpand: () => expanded = true,
          ),
        ),
      ),
    );

    expect(find.text('Zeitplan'), findsOneWidget);
    expect(find.text('Colosseum'), findsWidgets);
    await tester.tap(find.byTooltip('Zeitplan als Vollbild öffnen'));
    expect(expanded, isTrue);

    await tester.tap(find.text('Colosseum').first);
    await tester.pumpAndSettle();
    expect(find.text('Eintrag bearbeiten'), findsOneWidget);
    expect(find.text('Alle POI-Details bearbeiten'), findsOneWidget);

    await tester.tap(find.text('Alle POI-Details bearbeiten'));
    await tester.pumpAndSettle();
    expect(find.text('POI bearbeiten'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('Zusätzliche Details (JSON)'),
      300,
      scrollable: find
          .byWidgetPredicate(
            (widget) =>
                widget is Scrollable &&
                widget.axisDirection == AxisDirection.down,
          )
          .first,
    );
    expect(find.text('Zusätzliche Details (JSON)'), findsOneWidget);
    controller.dispose();
  });

  testWidgets('fullscreen schedule shows a lane per place and a fallback lane',
      (tester) async {
    final controller = _controller();
    await tester.pumpWidget(
        MaterialApp(home: FullscreenSchedulePage(controller: controller)));

    expect(find.text('Zeitplan · Vollbild'), findsOneWidget);
    expect(find.text('Rom'), findsOneWidget);
    expect(find.text('Ohne Ort & Platzhalter'), findsOneWidget);
    expect(find.text('Colosseum'), findsWidgets);
    expect(find.byTooltip('POI hinzufügen'), findsOneWidget);
    await tester.scrollUntilVisible(
      find.text('Noch nicht eingeplant'),
      400,
      scrollable: find
          .byWidgetPredicate(
            (widget) =>
                widget is Scrollable &&
                widget.axisDirection == AxisDirection.down,
          )
          .first,
    );
    expect(find.text('Noch nicht eingeplant'), findsOneWidget);
    controller.dispose();
  });
}
