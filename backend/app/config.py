"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Runtime settings for the Sales Operations AI Agent backend."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Sales Operations AI Agent"
    app_version: str = "1.0.0"

    # Model & agent configuration
    agent_mode: Literal["auto", "gemini", "demo"] = "auto"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    max_tool_turns: int = 6

    # Data & domain defaults
    default_reference_date: str = "2026-12-11"
    sales_csv_path: Path = BASE_DIR / "sales_records.csv"
    playbook_path: Path = BASE_DIR / "sales_playbook.txt"
    data_dictionary_path: Path = BASE_DIR / "data_dictionary.txt"

    @property
    def has_valid_gemini_key(self) -> bool:
        """Return True if a non-placeholder Gemini API key is configured."""
        key = self.gemini_api_key.strip()
        return bool(key) and key != "your_gemini_api_key_here"

    @property
    def resolved_mode(self) -> Literal["gemini", "demo"]:
        """Resolve effective execution mode based on settings and credentials."""
        if self.agent_mode == "demo":
            return "demo"
        if self.agent_mode == "gemini":
            return "gemini"
        return "gemini" if self.has_valid_gemini_key else "demo"


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()

