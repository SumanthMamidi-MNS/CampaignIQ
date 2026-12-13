"""Environment-driven settings. Loads .env from the repo root and from code/. Never logs keys."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

CODE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = CODE_DIR.parent
# The challenge inputs. Override with the CAMPAIGNIQ_DATASET_DIR environment variable when code/ is
# extracted outside the repository checkout (e.g. from code.zip next to a separate dataset/ folder).
DATASET_DIR = Path(os.environ.get("CAMPAIGNIQ_DATASET_DIR") or REPO_ROOT / "dataset").resolve()


def _load_env() -> None:
    # Real environment variables win; code/.env is loaded before the repo-root .env
    # only for variables that are still unset.
    for env_file in (REPO_ROOT / ".env", CODE_DIR / ".env"):
        if env_file.is_file():
            load_dotenv(env_file, override=False)


def _str(name: str, default: str = "") -> str:
    val = os.environ.get(name)
    return default if val is None or val.strip() == "" else val.strip()


def _int(name: str, default: int) -> int:
    try:
        return int(_str(name, str(default)))
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(_str(name, str(default)))
    except ValueError:
        return default


def _path(name: str, default: Path) -> Path:
    raw = _str(name)
    if not raw:
        return default
    p = Path(raw)
    return p if p.is_absolute() else REPO_ROOT / p


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    gemini_vision_model: str = "gemini-3.5-flash"
    gemini_fallback_model: str = "gemini-3.5-flash-lite,gemini-3.1-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b,qwen/qwen3.8-27b"
    gemini_rpm: int = 8
    groq_rpm: int = 25
    llm_max_retries: int = 6
    llm_timeout_s: int = 120
    llm_temperature: float = 0.1
    llm_cache_path: Path = CODE_DIR / ".cache" / "llm_cache.sqlite"
    usage_ledger_path: Path = CODE_DIR / ".cache" / "usage_ledger.jsonl"
    # Gemini thinking budget in tokens (0 disables thinking, -1 = model default).
    gemini_thinking_budget: int = -1
    # Actual prices paid (USD per 1M tokens). 0 on the free tier.
    gemini_input_price_per_m: float = 0.0
    gemini_output_price_per_m: float = 0.0
    groq_input_price_per_m: float = 0.0
    groq_output_price_per_m: float = 0.0
    # Paid list-price estimate for the report (USD per 1M tokens).
    gemini_list_input_price_per_m: float = 0.30
    gemini_list_output_price_per_m: float = 2.50
    groq_list_input_price_per_m: float = 0.59
    groq_list_output_price_per_m: float = 0.79
    extra: dict = field(default_factory=dict, compare=False)

    @property
    def has_gemini(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def has_groq(self) -> bool:
        return bool(self.groq_api_key)

    def __repr__(self) -> str:  # never expose keys
        return (
            f"Settings(gemini_model={self.gemini_model!r}, groq_model={self.groq_model!r}, "
            f"has_gemini={self.has_gemini}, has_groq={self.has_groq})"
        )


def load_settings() -> Settings:
    _load_env()
    gemini_model = _str("GEMINI_MODEL", "gemini-3.5-flash")
    return Settings(
        gemini_api_key=_str("GEMINI_API_KEY") or _str("GOOGLE_API_KEY"),
        gemini_model=gemini_model,
        gemini_vision_model=_str("GEMINI_VISION_MODEL", gemini_model),
        gemini_fallback_model=_str("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash-lite,gemini-3.1-flash-lite"),
        groq_api_key=_str("GROQ_API_KEY"),
        groq_model=_str("GROQ_MODEL", "openai/gpt-oss-120b,qwen/qwen3.8-27b"),
        gemini_rpm=_int("GEMINI_RPM", 8),
        groq_rpm=_int("GROQ_RPM", 25),
        llm_max_retries=_int("LLM_MAX_RETRIES", 6),
        llm_timeout_s=_int("LLM_TIMEOUT_S", 120),
        llm_temperature=_float("LLM_TEMPERATURE", 0.1),
        llm_cache_path=_path("LLM_CACHE_PATH", CODE_DIR / ".cache" / "llm_cache.sqlite"),
        usage_ledger_path=_path("USAGE_LEDGER_PATH", CODE_DIR / ".cache" / "usage_ledger.jsonl"),
        gemini_thinking_budget=_int("GEMINI_THINKING_BUDGET", -1),
        gemini_input_price_per_m=_float("GEMINI_INPUT_PRICE_PER_M", 0.0),
        gemini_output_price_per_m=_float("GEMINI_OUTPUT_PRICE_PER_M", 0.0),
        groq_input_price_per_m=_float("GROQ_INPUT_PRICE_PER_M", 0.0),
        groq_output_price_per_m=_float("GROQ_OUTPUT_PRICE_PER_M", 0.0),
        gemini_list_input_price_per_m=_float("GEMINI_LIST_INPUT_PRICE_PER_M", 0.30),
        gemini_list_output_price_per_m=_float("GEMINI_LIST_OUTPUT_PRICE_PER_M", 2.50),
        groq_list_input_price_per_m=_float("GROQ_LIST_INPUT_PRICE_PER_M", 0.59),
        groq_list_output_price_per_m=_float("GROQ_LIST_OUTPUT_PRICE_PER_M", 0.79),
    )
