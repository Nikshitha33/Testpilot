from __future__ import annotations

import os


def get_setting(name: str, default: str) -> str:
    return os.environ.get(name, default)


DATABASE_URL = get_setting("DATABASE_URL", "sqlite:///./testpilot.db")
APP_ENV = get_setting("APP_ENV", "development")
ALLOW_LOCALHOST_TARGETS = get_setting("TESTPILOT_ALLOW_LOCALHOST", "false").lower() == "true"
MAX_SPEC_BYTES = int(get_setting("MAX_SPEC_BYTES", str(1_000_000)))
MAX_REQUEST_BYTES = int(get_setting("MAX_REQUEST_BYTES", str(100_000)))
DEFAULT_TIMEOUT_SECONDS = float(get_setting("DEFAULT_TIMEOUT_SECONDS", "8"))
AI_API_KEY = get_setting("AI_API_KEY", "")
AI_BASE_URL = get_setting("AI_BASE_URL", "https://api.openai.com/v1")
AI_MODEL = get_setting("AI_MODEL", "gpt-4o-mini")
