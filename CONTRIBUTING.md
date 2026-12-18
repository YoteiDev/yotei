# Contributing

## Branch-Namen

Branches folgen dem Schema:

```
<MajorVersion>/<FunctionBlock>/<OptionalSubFunctionBlock>
```

Beispiele: `0/auth/invites`, `1/trips/phase-machine`, `0/ci-cd/workflows`

- `MajorVersion`: Ganzzahl, erhöht bei Major-Releases (aktuell `0` für Pre-1.0)
- `FunctionBlock`: kebab-case, fachlicher Block (z. B. `auth`, `trips`, `expenses`, `admin-panel`, `ci-cd`)
- `SubFunctionBlock`: optional, kebab-case

Ein CI-Check (`branch-name.yml`) erzwingt das Schema bei Pull Requests.

## Pull Requests

- Ein PR pro FunctionBlock; Draft bis ready for review
- Committer ist der jeweilige Autor-Account
- CI muss grün sein: Backend (ruff + pytest), Docker-Build, Flutter (analyze + test), Branch-Name
- PR-Template (`.github/PULL_REQUEST_TEMPLATE.md`) vollständig ausfüllen

## Repo-Standards

- **Sprache:** UI-Texte konsequent Deutsch
- **Löschen:** nur mit Bestätigungs-Dialog; Ideen bleiben im Ideenspeicher, POIs anderer Reisen bleiben erhalten
- **Accessibility:** Checkliste in [docs/accessibility.md](docs/accessibility.md) beachten (Labels, Kontrast, Touch-Ziele, Screenreader)
- **Backend:** ruff (line-length 120) + pytest müssen grün sein; keine neuen Dependencies ohne Absprache; API-Pfade enthalten nicht „register"
- **Tags:** `v0.2.0-dev.N` (annotated) auf `main` nach Merge; signierte APK landet automatisch am GitHub-Release

## Issues

- Bugs und Features über die Issue-Templates in `.github/ISSUE_TEMPLATE/` melden

## Lokale Entwicklung

```bash
docker compose up --build          # API auf :8000, CouchDB nur intern
cd backend && pip install -e ".[dev]" && pytest
```
