from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "Yotei"
    couchdb_url: str = "http://localhost:5984"
    couchdb_user: str = "admin"
    couchdb_password: str = "changeme"
    couchdb_db: str = "yotei"
    secret_key: str = "dev-only-change-me"
    bootstrap_token: str = ""
    access_token_expire_minutes: int = 720
    default_instance: str = "default"
    dev_insecure_auth: bool = False

    storage_backend: str = "local"
    storage_dir: str = "./data/storage"
    s3_endpoint_url: str = ""
    s3_bucket: str = ""
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_region: str = "us-east-1"
    s3_public_url: str = ""

    oidc_enabled: bool = False
    oidc_issuer_url: str = ""
    oidc_client_id: str = ""
    oidc_client_secret: str = ""
    oidc_redirect_uri: str = "http://localhost:8000/v1/auth/oidc/callback"
    oidc_default_role: str = "member"

    public_base_url: str = "http://localhost:8000"

    min_app_version: str = "0.2.0"  # App-Versionen darunter werden als inkompatibel gewarnt

    webauthn_rp_id: str = "localhost"
    webauthn_rp_name: str = "Yotei"
    webauthn_origins: str = ""  # leer = automatisch aus public_base_url
    # kommaseparierte SHA-256-Fingerprints der Android-Signing-Keys (assetlinks.json);
    # Default = Release-Key des offiziellen Yotei-Clients, via Env überschreibbar für eigene Builds
    android_package_name: str = "app.yotei"
    android_sha256_fingerprints: str = (
        "35:03:3D:3A:D4:98:AF:FC:79:6C:90:AC:15:4C:23:C0:90:0B:2B:0B:28:46:5C:D0:D6:EA:FA:8F:8F:D5:AE:12"
    )

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "yotei@localhost"
    smtp_use_tls: bool = True


settings = Settings()
