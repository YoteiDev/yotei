# Yotei — Architektur

## Stack-Entscheidungen

- **Backend:** FastAPI (Python 3.11+), modularer Monolith. Domain-Router unter `backend/app/modules/*`.
- **Datenbank:** CouchDB. Alle Dokumente tragen `instance_id` (Mandantenfähigkeit auf Instance-Ebene).
- **Sync:** CouchDB Lite im Flutter-Client repliziert über ein Sync-Gateway in FastAPI. CouchDB ist nie direkt aus dem Internet erreichbar.
- **Frontend:** Flutter (Android + iOS aus einer Codebase), Dark Mode default, Offline-First.
- **Auth:** Session-Cookies (Web) + Bearer (App), später OIDC und Passkeys/WebAuthN. Bis dahin `DEV_INSECURE_AUTH` (nur lokales Dev).
- **Plugins:** Registry in `app/core/plugins.py`; ein Plugin ist ein Modul in `app/plugins_impl/*` mit `plugin = Plugin(name=..., router=...)`.

## Dokumentmodell (CouchDB, Feld `type`)

| Typ | Inhalt |
|---|---|
| `instance` | Tenant, Settings, Rollen-Konfiguration |
| `user` / `membership` | User + Rolle pro Instance |
| `trip` | Reise mit Phase (`planning → pre_trip → during → pre_return → history`) |
| `participant` | User ↔ Trip, Trip-Rolle, Zahlungsanteil |
| `poi` | Ort / Restaurant / Aktivität (`category`), Geo, Bewertungen |
| `stay` / `flight` | Hotel (Check-in/out) / Flug mit Segmenten |
| `itinerary_item` | Tag/Uhrzeit → stay/flight/poi |
| `packing_list` / `packing_item` | Gepäck, Items mit `checked`, Kategorie |
| `expense` + `expense_item` | **Append-only Ledger**: Ort, Zeit, Währung, Bezahler, Verbraucher/Splits pro Artikel, Beleg als Attachment |
| `settlement` | Schuldenausgleich zwischen Teilnehmern |
| `appointment` | Check-ins, Tickets, Termine |
| `idea` | Ideenspeicher (Share-Intents: YouTube/Instagram/TikTok/Generic mit Metadaten), Status `inbox → assigned` |
| `audit_log` | Änderungsprotokoll |

## Money / Kostenverrechnung

CouchDB hat keine dokumentübergreifenden Transaktionen. Deshalb: Ausgaben sind ein **append-only Ledger** (`expense`, `expense_item`, `settlement` werden nie überschrieben). Offene Schulden werden deterministisch aus dem Ledger berechnet (clientseitig und serverseitig), nie als gespeicherter Kontostand. Beträge als Integer (Minor Units), Währung pro Trip.

## Sync & Konflikte

- Append-only-Dokumente (Expenses, Audit, Settlements): alle Revisionen bleiben erhalten, Auswertung reihenfolge-unabhängig.
- Packliste `checked`: Union-Merge (gepackt, wenn in irgendeiner Revision gepackt).
- Einfache Felder: Last-Writer-Wins.
- Phasenwechsel der Reise werden serverseitig validiert (State-Machine).

## Share-Intents / Ideenspeicher

`POST /v1/ideas/ingest {url, trip_id?}` erkennt die Plattform serverseitig (YouTube oEmbed, sonst OpenGraph), legt ein `idea`-Dokument an (Dedup via kanonische URL). Videos werden **nicht heruntergeladen**, nur Link + Metadaten + Thumbnail (Attachment).

## Backup / Restore / Export (Instance-Ebene)

- Backup: CouchDB-Replikation auf interne Backup-DB (zeitgesteuert) inkl. Attachments, plus Volume-Snapshot.
- Export/Import: Replikation → JSON-Dump pro Instance; Import mit ID-Remapping.

## Nächste Schritte

1. Auth (Session/OIDC/Passkeys) in `app/core/auth.py`
2. Trips: Phasen-State-Machine, Teilnehmer, Termine
3. POIs/Stays/Flights, Packlisten
4. Expense-Ledger + Splits + Schulden-Anzeige
5. Adminpanel (Web) + Audit
6. Plugins: Wetter, Währung, OCR, Maps, Languagepacks
