"""Environment-based configuration for the redCacti MCP server.

Never log or echo the API key. ``redact`` is provided for error paths.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_BASE_URL = "https://api.redcacti.com"
DEFAULT_TIMEOUT_S = 30.0
DEFAULT_LOG_LEVEL = "INFO"


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


@dataclass(frozen=True)
class Config:
    base_url: str
    api_key: str
    default_site_id: str | None
    timeout_s: float
    log_level: str

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env

        api_key = (env.get("REDCACTI_API_KEY") or "").strip()
        if not api_key:
            raise ConfigError(
                "REDCACTI_API_KEY is required. Create a key in the redCacti "
                "dashboard and set it in the MCP server environment."
            )
        if not api_key.startswith("rc_"):
            raise ConfigError(
                "REDCACTI_API_KEY does not look like a redCacti key "
                "(expected an 'rc_live_...' prefix)."
            )

        base_url = (env.get("REDCACTI_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")

        timeout_raw = env.get("REDCACTI_TIMEOUT_S")
        try:
            timeout_s = float(timeout_raw) if timeout_raw else DEFAULT_TIMEOUT_S
        except ValueError as exc:
            raise ConfigError(
                f"REDCACTI_TIMEOUT_S must be a number, got {timeout_raw!r}."
            ) from exc
        if timeout_s <= 0:
            raise ConfigError("REDCACTI_TIMEOUT_S must be positive.")

        default_site_id = (env.get("REDCACTI_DEFAULT_SITE_ID") or "").strip() or None

        log_level = (env.get("REDCACTI_LOG_LEVEL") or DEFAULT_LOG_LEVEL).upper()

        return cls(
            base_url=base_url,
            api_key=api_key,
            default_site_id=default_site_id,
            timeout_s=timeout_s,
            log_level=log_level,
        )


def redact(value: str | None) -> str:
    """Return a log-safe rendering of a secret (never the full value)."""
    if not value:
        return "<unset>"
    if len(value) <= 8:
        return "***"
    return f"{value[:8]}…***"
