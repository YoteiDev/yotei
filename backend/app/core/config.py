from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Yotei"
    couchdb_url: str = "http://localhost:5984"
    couchdb_user: str = "admin"
    couchdb_password: str = "changeme"
    couchdb_db: str = "yotei"
    secret_key: str = "dev-only-change-me"
    dev_insecure_auth: bool = True


settings = Settings()
