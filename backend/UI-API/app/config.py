"""Settings come from environment variables only: nothing is hard-coded."""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


def to_sqlalchemy_url(raw: str) -> str:
    """Convert a Supabase/Postgres URI to the psycopg 3 driver scheme and require SSL."""
    url = make_url(raw.strip())
    if url.get_backend_name() in ("postgres", "postgresql"):
        url = url.set(drivername="postgresql+psycopg")
        if "sslmode" not in url.query:
            url = url.update_query_dict({"sslmode": "require"})
    return url.render_as_string(hide_password=False)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Optional so the app can start and /health can say "not configured" instead of crashing.
    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    allowed_origins: str = Field(default="http://localhost:5173", alias="ALLOWED_ORIGINS")
    port: int = Field(default=8000, alias="PORT")

    @property
    def origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def sqlalchemy_url(self) -> str | None:
        return to_sqlalchemy_url(self.database_url) if self.database_url else None


@lru_cache
def get_settings() -> Settings:
    return Settings()
