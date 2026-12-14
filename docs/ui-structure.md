# UI-Struktur (Referenz)

## Home-Overview (`GET /v1/home`) — Kacheln in Prio-Reihenfolge

1. **Aktive Reise** (falls vorhanden) → Klick öffnet Trip
2. **Nächste anstehende Reise** (falls vorhanden) → Klick öffnet Trip
3. **Offene Schulden** (pro Trip, mit Settlement-Vorschlägen) → Klick öffnet Ausgaben der Reise
4. **Reiserückblicke mit Galerie** (Trips in `history`, inkl. Fotogalerie + Bewertungen) → Klick öffnet Trip-Historie
5. **Statistik** (abgeschlossene Reisen, Ausgaben pro Währung + in User-Währung, POIs besucht, Medien, Rezensionen) → Klick öffnet Statistik-Seite
6. **Einstellungen** → Klick öffnet Einstellungen (Adminpanel: `/admin/`)

## Kopfleiste (Header)

- Account mit Avatar (links/rechts)
- Aktuell ausgewählte Reise als **Drop-down-Menü** (Default: `GET /v1/trips/active`; alle Trips einzeln wählbar)

## Fußleiste (Bottom Navigation)

- **Reise** (aktiver Trip: Tagesplan, Termine, Packliste)
- **Ideen** (Inbox + Pool, Share-Intents)
- **Ausgaben/Rechnungen** (Ledger, Summary, offene Schulden)
- **Rezensionen** (Bewertungen/Ratings)

## Einzelne Seiten

Werden später im Detail beschrieben (je Feature-Seite).
