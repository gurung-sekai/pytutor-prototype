"""Application settings, read once from environment variables.

Every setting has a safe default so the prototype runs with no configuration
at all (in offline mode). Copy ``.env.example`` to ``.env`` to override them.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from pytutor.models import Condition

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# The single fixed follow-up question used in condition C1. It is deliberately
# generic so it works for every exercise and never hints at the answer.
DEFAULT_C1_QUESTION = (
    "Can you walk me through how you got your answer, step by step, "
    "saying which lines run and in what order?"
)


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_limit(name: str, default: int | None) -> int | None:
    """A positive integer, or None when the variable is set but empty/0 (= no limit)."""
    value = os.getenv(name)
    if value is None:
        return default
    value = value.strip()
    if not value or value == "0":
        return None
    limit = int(value)
    if limit < 0:
        raise ValueError(f"{name} must be a positive whole number or empty.")
    return limit


def _env_path(name: str, default: Path) -> Path:
    value = os.getenv(name)
    path = Path(value) if value else default
    return path if path.is_absolute() else PROJECT_ROOT / path


@dataclass(frozen=True)
class Settings:
    """Immutable bundle of runtime settings.

    ``llm_mode`` is one of:
      * ``"auto"``    - use Groq when ``GROQ_API_KEY`` is set, otherwise offline.
      * ``"groq"``    - always use Groq (fails at start-up without a key).
      * ``"offline"`` - never call an LLM; use the rule-based backend only.
    """

    groq_api_key: str | None = None
    model: str = "openai/gpt-oss-120b"
    temperature: float = 0.2
    llm_timeout_seconds: float = 30.0
    llm_max_attempts: int = 2
    llm_mode: str = "auto"

    default_condition: Condition = Condition.C2
    allow_condition_switch: bool = True
    show_diagnosis_labels: bool = False
    c1_question: str = DEFAULT_C1_QUESTION

    exercises_path: Path = field(default=PROJECT_ROOT / "data" / "exercises.json")
    categories_path: Path = field(default=PROJECT_ROOT / "data" / "categories.json")
    log_path: Path = field(default=PROJECT_ROOT / "logs" / "interactions.jsonl")
    # Serve only the first N exercises from the data file (None = all of them).
    # A temporary way to shorten the course without deleting content.
    exercise_limit: int | None = None

    @property
    def uses_groq(self) -> bool:
        if self.llm_mode == "offline":
            return False
        if self.llm_mode == "groq":
            return True
        return bool(self.groq_api_key)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            groq_api_key=os.getenv("GROQ_API_KEY") or None,
            model=os.getenv("PYTUTOR_MODEL", cls.model),
            temperature=float(os.getenv("PYTUTOR_TEMPERATURE", cls.temperature)),
            llm_timeout_seconds=float(os.getenv("PYTUTOR_LLM_TIMEOUT", cls.llm_timeout_seconds)),
            llm_max_attempts=int(os.getenv("PYTUTOR_LLM_MAX_ATTEMPTS", cls.llm_max_attempts)),
            llm_mode=os.getenv("PYTUTOR_LLM_MODE", cls.llm_mode).strip().lower(),
            default_condition=Condition(os.getenv("PYTUTOR_DEFAULT_CONDITION", "C2").upper()),
            allow_condition_switch=_env_bool("PYTUTOR_ALLOW_CONDITION_SWITCH", True),
            show_diagnosis_labels=_env_bool("PYTUTOR_SHOW_DIAGNOSIS_LABELS", False),
            c1_question=os.getenv("PYTUTOR_C1_QUESTION", DEFAULT_C1_QUESTION),
            exercises_path=_env_path("PYTUTOR_EXERCISES_PATH", PROJECT_ROOT / "data" / "exercises.json"),
            categories_path=_env_path("PYTUTOR_CATEGORIES_PATH", PROJECT_ROOT / "data" / "categories.json"),
            log_path=_env_path("PYTUTOR_LOG_PATH", PROJECT_ROOT / "logs" / "interactions.jsonl"),
            exercise_limit=_env_limit("PYTUTOR_EXERCISE_LIMIT", 3),
        )
