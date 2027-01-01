from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    
    # Application Settings
    app_name: str = "Messaging API"
    environment: str = "development"

    # CORS Settings (automatically reads ORIGIN from .env)
    origin: str = "http://localhost:8000,http://127.0.0.1:8000"

    # Database Settings (automatically reads DATABASE_URL from .env)
    database_url: str = "sqlite:///./message.db"

    # Authentication Settings (automatically reads SECRET_KEY & ACCESS_TOKEN_EXPIRATION)
    algorithm: str = "HS256"
    secret_key: str
    access_token_expiration: int = 30

    @field_validator("secret_key")
    @classmethod
    def validate_secret_key_length(cls, value: str) -> str:
        if len(value) < 32:
            raise ValueError(
                "SECRET_KEY must be at least 32 characters long for security."
            )
        return value

    @field_validator("database_url")
    @classmethod
    def use_psycopg2(cls, value: str) -> str:
        # Render gives postgres:// or postgresql:// URLs; we install psycopg2
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                return "postgresql+psycopg2://" + value[len(prefix):]
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.origin.split(",") if item.strip()]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()