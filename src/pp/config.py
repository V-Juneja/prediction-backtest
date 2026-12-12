"""Repository defaults and environment overrides; secret values are never logged."""

import os
import tomllib
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


def load_config() -> dict:
    """Load defaults, then PP_SECTION_KEY overrides (.env < process environment).

    PP_BUDGET_USD overrides budget.usd. Other existing settings use e.g.
    PP_SIZING_BANKROLL; override values follow the default setting's type.
    """
    load_dotenv(ROOT / ".env", override=False)
    with (ROOT / "config" / "default.toml").open("rb") as stream:
        config = tomllib.load(stream)
    for section, settings in config.items():
        for key, default in settings.items():
            value = os.environ.get(f"PP_{section}_{key}".upper())
            if value is None:
                continue
            if isinstance(default, str):
                settings[key] = value
            elif isinstance(default, list):
                settings[key] = tomllib.loads(f"value = {value}")["value"]
            else:
                settings[key] = type(default)(value)
    return config


def get_secret(name: str) -> str | None:
    """Read an environment secret without logging it; empty values mean unset."""
    load_dotenv(ROOT / ".env", override=False)
    return os.environ.get(name) or None
