from __future__ import annotations

from functools import lru_cache
from typing import Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field, ValidationError

import os


class Settings(BaseModel):
    SUPABASE_DB_URL: Optional[str] = Field(default=None)
    GHL_WEBHOOK_URL: Optional[str] = Field(default=None)
    LOOP_SECONDS: int = Field(default=600)
    COUNTRY_CODE: str = Field(default="PA")
    UA_ROTATION: bool = Field(default=True)

    USE_SUPABASE: bool = Field(default=False)

    @classmethod
    def load(cls) -> "Settings":
        load_dotenv()
        data = {
            "SUPABASE_DB_URL": os.getenv("SUPABASE_DB_URL") or None,
            "GHL_WEBHOOK_URL": os.getenv("GHL_WEBHOOK_URL") or None,
            "LOOP_SECONDS": cls._parse_int(os.getenv("LOOP_SECONDS"), default=600),
            "COUNTRY_CODE": (os.getenv("COUNTRY_CODE") or "PA").upper(),
            "UA_ROTATION": cls._parse_bool(os.getenv("UA_ROTATION"), default=True),
        }
        settings = cls.model_validate(data)
        settings.USE_SUPABASE = bool(settings.SUPABASE_DB_URL)
        return settings

    @staticmethod
    def _parse_int(value: Optional[str], default: int) -> int:
        if not value:
            return default
        try:
            return int(value)
        except ValueError:
            return default

    @staticmethod
    def _parse_bool(value: Optional[str], default: bool) -> bool:
        if value is None:
            return default
        return value.strip().lower() in {"1", "true", "yes", "y", "on"}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    try:
        return Settings.load()
    except ValidationError as exc:
        raise RuntimeError(f"Invalid configuration: {exc}") from exc
