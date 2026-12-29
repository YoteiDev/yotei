import 'package:flutter_test/flutter_test.dart';
import 'package:yotei/features/trips/timeline_models.dart';

void main() {
  group('trip days', () {
    test('includes both trip boundaries', () {
      final days =
          tripDays({'start_date': '2026-07-01', 'end_date': '2026-07-03'});
      expect(days.map(formatDay), ['2026-07-01', '2026-07-02', '2026-07-03']);
    });

    test('uses seven fallback days when no start is set', () {
      final days = tripDays({});
      expect(days, hasLength(7));
      expect(days.first, dayOnly(DateTime.now()));
    });

    test('includes every day of a multi-day item', () {
      final item = {'date': '2026-07-01', 'end_date': '2026-07-03'};
      expect(itemOnDay(item, DateTime(2026, 7, 1)), isTrue);
      expect(itemOnDay(item, DateTime(2026, 7, 2)), isTrue);
      expect(itemOnDay(item, DateTime(2026, 7, 3)), isTrue);
      expect(itemOnDay(item, DateTime(2026, 7, 4)), isFalse);
    });
  });

  group('schedule times', () {
    test('parses, formats, and snaps quarter hours', () {
      expect(parseMinutes('09:45'), 585);
      expect(parseMinutes('24:00'), isNull);
      expect(parseMinutes('invalid'), isNull);
      expect(formatMinutes(585), '09:45');
      expect(snapMinutes(592), 585);
      expect(snapMinutes(598), 600);
    });

    test('moves an item and preserves its duration', () {
      final body = moveItemBody(
        {'date': '2026-07-01', 'time': '09:00', 'end_time': '10:30'},
        DateTime(2026, 7, 3),
        11 * 60 + 7,
      );
      expect(body, {
        'date': '2026-07-03',
        'end_date': null,
        'time': '11:00',
        'end_time': '12:30',
      });
    });

    test('moves a multi-day item without losing its day span', () {
      final body = moveItemBody(
        {
          'date': '2026-07-01',
          'end_date': '2026-07-03',
          'time': '09:00',
          'end_time': '10:00'
        },
        DateTime(2026, 7, 5),
        12 * 60,
      );
      expect(body['date'], '2026-07-05');
      expect(body['end_date'], '2026-07-07');
      expect(body['time'], '12:00');
      expect(body['end_time'], '13:00');
    });

    test('resize handles cannot cross the opposite boundary', () {
      final item = {'date': '2026-07-01', 'time': '09:00', 'end_time': '10:00'};
      expect(resizeItemBody(item, startMinutes: 10 * 60)['time'], '09:45');
      expect(resizeItemBody(item, endMinutes: 9 * 60)['end_time'], '09:15');
    });
  });

  group('place hierarchy', () {
    final place = {'id': 'poi:place-1', 'name': 'Rom', 'category': 'city'};
    final child = {
      'id': 'poi:child-1',
      'name': 'Colosseum',
      'category': 'sight',
      'parent_id': 'poi:place-1',
    };
    final pois = [place, child];

    test('resolves prefixed and legacy raw POI references', () {
      final item = {'ref_type': 'poi', 'ref_id': 'child-1'};
      expect(poiForItem(item, pois), same(child));
      expect(laneForItem(item, pois), 'place-1');
    });

    test('keeps placeholders and unassigned POIs in the fallback lane', () {
      expect(laneForItem({'kind': 'note'}, pois), 'unassigned');
      expect(laneForItem({'ref_type': 'poi', 'ref_id': 'missing'}, pois),
          'unassigned');
      expect(
          unassignedPois([
            place,
            child,
            {...child, 'id': 'poi:child-2', 'parent_id': null},
          ]),
          hasLength(1));
    });

    test('treats a parent from another trip as unassigned locally', () {
      final sharedChild = {...child, 'parent_id': 'poi:other-place'};
      final item = {'ref_type': 'poi', 'ref_id': 'child-1'};
      expect(laneForItem(item, [sharedChild]), 'unassigned');
      expect(unassignedPois([sharedChild]), [same(sharedChild)]);
    });

    test('does not treat a null parent as a real place', () {
      expect(childPois(null, pois), isEmpty);
      expect(childPois('place-1', pois), [same(child)]);
    });
  });
}
