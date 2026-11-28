"""Environment settings, shared by the API (app/) and the ingestion CLI (scripts/)."""
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # All optional so the app can start and /health can say "not configured" instead of crashing.
    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    groq_api_key: str | None = Field(default=None, alias="GROQ_API_KEY")
    allowed_origins: str = Field(default="http://localhost:5173", alias="ALLOWED_ORIGINS")
    port: int = Field(default=8001, alias="PORT")
    # Only needed for `scripts.ingest --upload` (Supabase Storage REST API)
    supabase_url: str | None = Field(default=None, alias="SUPABASE_URL")
    supabase_service_role_key: str | None = Field(default=None, alias="SUPABASE_SERVICE_ROLE_KEY")

    # Evals (Test Arena): LangSmith is used for evaluation only (tracing stays off)
    langsmith_api_key: str | None = Field(default=None, alias="LANGSMITH_API_KEY")
    langsmith_endpoint: str | None = Field(default=None, alias="LANGSMITH_ENDPOINT")  # EU: https://eu.api.smith.langchain.com
    langsmith_project: str = Field(default="ai-audit-evals", alias="LANGSMITH_PROJECT")
    judge_model: str = Field(default="gpt-6.2-astra", alias="JUDGE_MODEL")
    generator_model: str | None = Field(default=None, alias="GENERATOR_MODEL")  # default: the judge model

    @property
    def test_generator_model(self) -> str:
        return self.generator_model or self.judge_model

    @property
    def origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def conninfo(self) -> str | None:
        """A libpq connection string; Supabase requires SSL, so default to sslmode=require."""
        if not self.database_url:
            return None
        url = self.database_url.strip()
        if "sslmode=" not in url:
            url += ("&" if "?" in url else "?") + "sslmode=require"
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
