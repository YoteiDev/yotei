# Yotei — Architektur

## Stack-Entscheidungen

- **Backend:** FastAPI (Python 3.11+), modularer Monolith. Domain-Router unter `backend/app/modules/*`.
- **Datenbank:** CouchDB, **rein intern** (kein Port-Mapping in `docker-compose.yml`, nur API ist exponiert). Alle Dokumente tragen `instance_id`.
- **Sync:** Flutter-App (CouchDB Lite) repliziert über das **FastAPI-Gateway** (`/v1/sync/*`: `_changes`, `_bulk_docs`, `_bulk_get`, `_revs_diff`) mit JWT-Auth und Instance-Filter. CouchDB ist nie direkt erreichbar.
- **Frontend:** Flutter (Android + iOS), Dark Mode default, Offline-First.
- **Adminpanel:** FastAPI + Jinja2-Templates auf **Tabler.io** (lokal vendored unter `app/static/vendor/tabler/`), Session-Cookie-Auth.
- **Plugins:** Registry in `app/core/plugins.py`; Plugins liegen in `app/plugins_impl/*`.
- **CI/CD:** `.github/workflows/` — backend-ci (ruff+pytest), docker-ci (compose validate + image build), frontend-ci (flutter analyze/test), branch-name (Branch-Schema), release (GHCR-Publish auf `v*.*.*` Tags).
- **Branch-Namen:** `<MajorVersion>/<FunctionBlock>/<SubFunctionBlock>` (siehe `CONTRIBUTING.md`), z. B. `0/auth/invites`.

## Auth (einladungsbasiert, kein offenes Registrieren)

- Passwörter: Argon2 (`argon2-cffi`); Tokens: JWT (HS256, `SECRET_KEY`), als Bearer (App) oder HttpOnly-Cookie `yotei_token` (Adminpanel).
- Es gibt **keinen** öffentlichen Registrierungs-Endpunkt (per Test abgesichert: `test_no_public_registration_route`).
- **Bootstrap:** `POST /v1/auth/bootstrap` mit `BOOTSTRAP_TOKEN` legt den ersten Admin einer Instance an — nur einmal pro Instance möglich.
- **Einladungen:** Admin legt Invite an (`POST /v1/auth/invites`, Rolle admin/member/viewer, 72 h gültig, Token wird nur gehasht gespeichert und einmalig angezeigt). Annahme: `POST /v1/auth/invites/accept` (Token + Name + Passwort) → User + Membership. Widerruf: `POST /v1/auth/invites/{id}/revoke`.
- **RBAC:** `require_instance_role(...)` prüft die Membership-Rolle der aktuellen Instance (`X-Instance-ID`).

## Dokumentmodell (CouchDB, Feld `type`)

| Typ | Inhalt |
|---|---|
| `user` | E-Mail, Name, Argon2-Hash, Status (active/suspended) |
| `membership` | user ↔ instance, Rolle |
| `invite` | Einladungs-Token-Hash, Rolle, Ablauf, Status (pending/accepted/revoked) |
| `trip` | Reise mit Phase (`planning → pre_trip → during → pre_return → history`) |
| `participant` | User ↔ Trip, Trip-Rolle, Zahlungsanteil |
| `poi` | Ort / Restaurant / Aktivität (`category`), Geo, Bewertungen; Städte/Orte als Wrapper über `parent_id` |
| `stay` / `flight` | Hotel (Check-in/out) / Flug mit Segmenten |
| `itinerary_item` | Tag, Start/Ende und Uhrzeiten → stay/flight/poi; `kind` für Einträge, Notizen, offene Punkte und optionale POIs |
| `packing_list` / `packing_item` | Gepäck, Items mit `checked`, Kategorie |
| `expense` + `expense_item` | **Append-only Ledger**: Ort, Zeit, Währung, Bezahler, Verbraucher/Splits pro Artikel, Beleg als Attachment |
| `settlement` | Schuldenausgleich zwischen Teilnehmern |
| `appointment` | Check-ins, Tickets, Termine |
| `idea` | Ideenspeicher (Share-Intents), Status `inbox → assigned` |
| `audit_log` | Änderungsprotokoll |

## Money / Kostenverrechnung

Append-only Ledger (`expense`, `expense_item`, `settlement` werden nie überschrieben). Offene Schulden werden deterministisch aus dem Ledger berechnet, nie als gespeicherter Kontostand. Beträge als Integer (Minor Units), Währung pro Trip.

## Sync & Merge-Strategien (`app/modules/sync/merge.py`)

- `append_only`: alle Revisionen bleiben erhalten (Expenses, Audit, Settlements)
- `union_checked`: Packlisten-Items gelten als gepackt, wenn in irgendeiner Revision gepackt
- `lww`: Last-Writer-Wins für einfache Felder (Zeitstempel)

## Share-Intents / Ideenspeicher

`POST /v1/ideas/ingest {url, trip_id?}` — Plattform-Erkennung + Metadaten (YouTube oEmbed, sonst OpenGraph), Dedup via kanonische URL. Videos werden nicht heruntergeladen.

## Backup / Restore / Export / Import (Server = Instanz)

- **API (Admin):** `GET/PUT /v1/admin/settings`, `GET /v1/admin/audit`, `GET /v1/admin/export` (JSON-Download, ohne `password_hash`/`token_hash`/Reset-Tokens), `POST /v1/admin/import?mode=merge|replace`, `POST /v1/admin/backups` (Snapshot ins Storage), `GET /v1/admin/backups`, `POST /v1/admin/backups/{id}/restore?mode=replace`
- **Volume/DB-Ebene:** zusätzlich CouchDB-Replikation auf Backup-DB + Volume-Snapshot (`couchdb_data`, `storage_data`) für Datei-Backups (Medien, Backup-JSONs).

## Nächste Schritte

1. Trips: Phasen-State-Machine, Teilnehmer, Termine, Itinerary
2. POIs/Stays/Flights, Packlisten
3. Expense-Ledger + Splits + Schulden-Anzeige
4. OIDC + Passkeys/WebAuthN in der Auth
5. Plugins: Wetter, Währung, OCR, Maps, Languagepacks
