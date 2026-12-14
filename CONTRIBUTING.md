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

## Lokale Entwicklung

```bash
docker compose up --build          # API auf :8000, CouchDB nur intern
cd backend && pip install -e ".[dev]" && pytest
```
CI retrigger via docs touch
