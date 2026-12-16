"""Validated, immutable application settings loaded at the app boundary."""

import os
from dataclasses import dataclass
from typing import Mapping

from dotenv import load_dotenv

_PLACEHOLDER_KEYS = {
    "your_secure_random_secret_here",
    "your_api_key_here",
    "change-me",
    "changeme",
}


@dataclass(frozen=True, slots=True)
class Settings:
    app_env: str
    api_auth_key: str
    trust_proxy: bool
    enable_ltm: bool
    ltm_entry_cap: int
    ltm_similarity_threshold: float
    ltm_ttl_days: int
    uvicorn_reload: bool
    embedding_model: str
    memory_top_k: int
    cors_origins: tuple[str, ...]
    rate_limit_per_minute: int

    @property
    def valid(self) -> bool:
        return _is_real_key(self.api_auth_key)


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Load and validate settings without exposing keys in messages or logs."""
    if env is None:
        load_dotenv()
        values: Mapping[str, str] = os.environ
    else:
        values = env
    app_env = values.get("APP_ENV", "development").strip().lower()
    api_auth_key = values.get("API_AUTH_KEY", "").strip()
    if app_env == "production" and not _is_real_key(api_auth_key):
        raise ValueError("APP_ENV=production requires a non-placeholder API_AUTH_KEY")
    enable_ltm = _boolean(
        values.get("ENABLE_LTM"), default=app_env != "production", name="ENABLE_LTM"
    )
    trust_proxy = _boolean(values.get("TRUST_PROXY"), default=False, name="TRUST_PROXY")
    uvicorn_reload = _boolean(
        values.get("UVICORN_RELOAD"),
        default=app_env in {"development", "local"},
        name="UVICORN_RELOAD",
    )
    entry_cap = int(values.get("LTM_ENTRY_CAP", "500"))
    similarity_threshold = float(values.get("LTM_SIMILARITY_THRESHOLD", "0.35"))
    ttl_days = int(values.get("LTM_TTL_DAYS", "7"))
    embedding_model = values.get("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    memory_top_k = int(values.get("MEMORY_TOP_K", "5"))
    cors_origins = tuple(
        origin.strip()
        for origin in values.get(
            "CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        ).split(",")
        if origin.strip()
    )
    rate_limit_per_minute = int(values.get("RATE_LIMIT_PER_MINUTE", "10"))
    if entry_cap < 1:
        raise ValueError("LTM_ENTRY_CAP must be at least 1")
    if not 0 <= similarity_threshold <= 1:
        raise ValueError("LTM_SIMILARITY_THRESHOLD must be between 0 and 1")
    if ttl_days < 1:
        raise ValueError("LTM_TTL_DAYS must be at least 1")
    if memory_top_k < 1:
        raise ValueError("MEMORY_TOP_K must be at least 1")
    if rate_limit_per_minute < 1:
        raise ValueError("RATE_LIMIT_PER_MINUTE must be at least 1")
    return Settings(
        app_env=app_env,
        api_auth_key=api_auth_key,
        trust_proxy=trust_proxy,
        enable_ltm=enable_ltm,
        ltm_entry_cap=entry_cap,
        ltm_similarity_threshold=similarity_threshold,
        ltm_ttl_days=ttl_days,
        uvicorn_reload=uvicorn_reload,
        embedding_model=embedding_model,
        memory_top_k=memory_top_k,
        cors_origins=cors_origins,
        rate_limit_per_minute=rate_limit_per_minute,
    )


def _is_real_key(value: str) -> bool:
    return bool(value) and value.casefold() not in _PLACEHOLDER_KEYS


def _boolean(value: str | None, *, default: bool, name: str) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be true or false")
