import 'package:flutter/material.dart';

class TripPage extends StatelessWidget {
  const TripPage({super.key, required this.trip});

  final Map<String, dynamic>? trip;

  static const _phaseLabels = {
    'planning': ('Planung', Icons.edit_note, 'Packliste, Termine, POIs und Ausgaben vorbereiten.'),
    'pre_trip': ('Vor der Reise', Icons.checklist, 'Checkliste abarbeiten — bald geht es los.'),
    'during': ('Unterwegs', Icons.flight, 'Heute: Tagesplan und Termine der Reise.'),
    'pre_return': ('Vor der Rückkehr', Icons.flight_land, 'Rückkehr planen, Ausgaben finalisieren.'),
    'history': ('Historie', Icons.photo_album, 'Rückblick: Galerie, Ausgaben und Bewertungen.'),
  };

  @override
  Widget build(BuildContext context) {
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
    final phase = trip!['phase']?.toString() ?? 'planning';
    final (label, icon, hint) = _phaseLabels[phase] ?? _phaseLabels['planning']!;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Card(
          child: ListTile(
            leading: Icon(icon),
            title: Text(trip!['title']?.toString() ?? 'Reise'),
            subtitle: Text(
              'Phase: $label · ${trip!['start_date'] ?? '…'} – ${trip!['end_date'] ?? '…'}',
            ),
          ),
        ),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Text(hint),
          ),
        ),
      ],
    );
  }
}
