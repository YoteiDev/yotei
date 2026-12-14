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


settings = Settings()
