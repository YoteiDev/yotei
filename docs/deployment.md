# Yotei — Deployment auf eigenem Server (Traefik + Authentik)

Diese Anleitung beschreibt das produktive Aufsetzen einer Yotei-Instanz hinter einem
bestehenden **Traefik** (Reverse Proxy, TLS via Let's Encrypt) mit **Authentik** als
OIDC-Identity-Provider. Ein Server = eine Instanz.

## 1. Voraussetzungen

- Server mit Docker + Docker Compose Plugin
- Laufender Traefik mit einem externen Docker-Netzwerk (Standard: `traefik`), das hier
  per `TRAEFIK_NETWORK` konfigurierbar ist
- Traefik-Entrypoint `websecure` + Cert-Resolver (Standard: `letsencrypt`) — anpassbar
  über `TRAEFIK_ENTRYPOINTS` / `TRAEFIK_CERT_RESOLVER`
- DNS: A/AAAA-Record für `YOTEI_DOMAIN` (z. B. `yotei.example.com`) auf den Server
- Authentik-Instanz (z. B. `auth.example.com`)

## 2. Authentik: OAuth2/OpenID-Provider anlegen

1. In Authentik: **Applications → Providers → Create** → Typ **OAuth2/OpenID Provider**
2. Name z. B. `Yotei`; **Authorization flow** und **Signing Key** (RS256, Default) wählen
3. **Redirect URIs** (strict): `https://<YOTEI_DOMAIN>/v1/auth/oidc/callback`
4. Client ID z. B. `yotei` notieren, **Client Secret** kopieren
5. Anwendung anlegen (**Applications → Applications → Create**) und den Provider zuweisen

Die Issuer-URL hat bei Authentik die Form:

```
https://auth.example.com/application/o/<provider-slug>/
```

Yotei liest die Endpunkte (Authorize/Token/JWKS) automatisch per OIDC Discovery
(`<issuer>/.well-known/openid-configuration`) — es müssen keine Keycloak-Pfade konfiguriert werden.

## 3. Yotei auf dem Server einrichten

```bash
mkdir -p /opt/yotei && cd /opt/yotei
git clone https://github.com/YoteiDev/yotei.git .   # oder nur deploy/ + docs/ kopieren
cp deploy/.env.example deploy/.env
$EDITOR deploy/.env        # Werte eintragen (siehe deploy/.env.example)
docker compose -f deploy/docker-compose.yml up -d
docker compose -f deploy/docker-compose.yml logs -f api
```

Wichtige `.env`-Werte:

| Variable | Bedeutung |
|---|---|
| `YOTEI_DOMAIN` | öffentlicher Hostname, muss zum Traefik-Label passen |
| `YOTEI_IMAGE_TAG` | GHCR-Image-Tag, z. B. `v0.2.0-dev.1` (Dev) oder `latest` |
| `SECRET_KEY` / `BOOTSTRAP_TOKEN` | `openssl rand -hex 32` |
| `COUCHDB_USER` / `COUCHDB_PASSWORD` | Admin-Zugang für CouchDB (nur internes Netz) |
| `OIDC_ISSUER_URL` | Authentik-Issuer inkl. Pfad, z. B. `https://auth.example.com/application/o/yotei/` |
| `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` | aus dem Authentik-Provider |
| `OIDC_REDIRECT_URI` | `https://<YOTEI_DOMAIN>/v1/auth/oidc/callback` |
| `SMTP_*` | optional, für Einladungen / Passwort-Reset / Erinnerungen |

CouchDB veröffentlicht **keine Ports** — der Zugriff läuft ausschließlich über die API
im internen Netz. Medien liegen im Volume `storage_data` (`/data/storage`) oder in S3
(`STORAGE_BACKEND=s3`).

## 4. Ersten Admin anlegen (Bootstrap)

Einmalig, nur solange noch kein Admin existiert:

```bash
curl -X POST "https://<YOTEI_DOMAIN>/v1/auth/bootstrap" \
  -H "Content-Type: application/json" \
  -d '{"bootstrap_token": "<BOOTSTRAP_TOKEN>", "instance_id": "default",
       "email": "admin@example.com", "name": "Admin", "password": "<min-10-zeichen>"}'
```

Danach ist Bootstrap deaktiviert.

## 5. Prüfung

- Statusseite (öffentlich): `https://<YOTEI_DOMAIN>/status` bzw. JSON: `/v1/status`
- Admin-Panel: `https://<YOTEI_DOMAIN>/admin/` (lokaler Login oder **SSO** über Authentik)
- API-Doku (Dev): `https://<YOTEI_DOMAIN>/docs`
- API-Test mit Token:

```bash
TOKEN=$(curl -s -X POST "https://<YOTEI_DOMAIN>/v1/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"email": "admin@example.com", "password": "..."}' | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
curl -s "https://<YOTEI_DOMAIN>/v1/trips" -H "Authorization: Bearer $TOKEN" -H "X-Instance-ID: default"
```

## 6. Dev-Images

Dev-Releases werden als Tag `vX.Y.Z-dev.N` veröffentlicht und landen als
`ghcr.io/yoteidev/yotei-backend:vX.Y.Z-dev.N` **und** `...:dev` im GHCR.
Stabile Releases (ohne `-`) landen zusätzlich als `...:latest`.
In `deploy/.env` entsprechend `YOTEI_IMAGE_TAG` setzen.

## 7. Backup / Restore

Über das Admin-Panel (`/admin/settings`): Export (JSON, Secrets werden entfernt),
Import (merge/replace), Backups (als Datei im Storage) + Restore. Zusätzlich liegen
alle Daten in den Docker-Volumes `couchdb_data` und `storage_data`.
