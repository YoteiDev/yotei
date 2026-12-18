# Accessibility (A11y) — Checkliste

Gilt für alle UI-Änderungen in der Flutter-App (`frontend/`). Ziel: App ist mit Screenreader und nur Tastatur bedienbar.

## Grundlagen
- [ ] Jedes interaktive Element hat ein verständliches Label (`Semantics` / `labelText` / `tooltip`), nicht nur ein Icon
- [ ] Touch-Ziele mindestens 48×48 dp
- [ ] Kontrast Text/Hintergrund mindestens 4.5:1 (bzw. 3:1 bei großer Schrift)
- [ ] Wichtige Infos nicht nur über Farbe vermittelt (z. B. zusätzlich Icon/Text)
- [ ] `flutter analyze` meldet keine `semantics`-Warnungen

## Formulare & Feedback
- [ ] Textfelder haben `labelText` und ggf. `hintText`; Fehlermeldungen sind als Text sichtbar (nicht nur rot)
- [ ] Lade-/Fehlerzustände sind screenreader-tauglich angesagt (z. B. `Semantics(label: 'Lädt…')` bzw. Fehlertext im UI)
- [ ] Bestätigungs-Dialoge (Löschen etc.) sind fokussierbar und per Tastatur erreichbar

## Navigation & Fokus
- [ ] Fokus-Reihenfolge ist logisch; `autofocus` nur wo sinnvoll
- [ ] `TextField`s mit `textInputAction` und `onSubmitted` (Login-Fluss komplett per Tastatur bedienbar)
- [ ] Dynamische Inhalte (Banner, SnackBar) werden angesagt (`Semantics` / `liveRegion`)

## Prüfung
- [ ] Manuell mit TalkBack (Android) getestet: Login, Navigation, mindestens eine formularlastige Seite
- [ ] `flutter test` deckt neue Widgets ab, soweit sinnvoll
