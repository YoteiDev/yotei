from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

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


settings = Settings()
