"""Pydantic data models shared across the application.

Three groups live here:

* **Content** - exercises and diagnostic categories loaded from ``data/``.
* **Requests** - the JSON bodies the browser is allowed to send.
* **Tutor outputs** - the structured follow-up questions and diagnoses that
  the LLM (or the rule-based fallback) must produce. ``validator.py`` builds on
  these with exercise-specific checks.

Fields marked *hidden* must never be serialised to the browser before the
diagnostic stage has ended; see ``Exercise.public_view``.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# --------------------------------------------------------------------------
# Enums
# --------------------------------------------------------------------------


class Condition(str, Enum):
    """The three diagnostic modes preserved from PyTutor Mini."""

    C0 = "C0"  # no follow-up question
    C1 = "C1"  # one fixed follow-up question
    C2 = "C2"  # one targeted, non-leading follow-up question

    @property
    def has_followup(self) -> bool:
        return self is not Condition.C0


class Stage(str, Enum):
    """Where an attempt is in the learning flow."""

    AWAITING_FOLLOWUP = "awaiting_followup"
    COMPLETE = "complete"


# --------------------------------------------------------------------------
# Content
# --------------------------------------------------------------------------


class WrongAnswer(BaseModel):
    """A known wrong prediction and the misconception it usually signals."""

    output: str
    category: str


class Exercise(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    title: str
    topic: Literal["loops", "conditionals"]
    difficulty: Literal["intro", "core", "stretch"]
    instructions: str
    code: str

    # Hidden fields: server-side only until the attempt is complete.
    expected_output: str
    explanation: str
    target_categories: list[str]
    common_wrong_answers: list[WrongAnswer] = Field(default_factory=list)
    probe_question: str

    def public_view(self) -> dict:
        """The only representation of an exercise that may reach the browser
        before diagnosis. Uses an allow-list so new hidden fields stay hidden."""
        return {
            "id": self.id,
            "title": self.title,
            "topic": self.topic,
            "difficulty": self.difficulty,
            "instructions": self.instructions,
            "code": self.code,
        }

    def summary_view(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "topic": self.topic,
            "difficulty": self.difficulty,
        }


class Category(BaseModel):
    """A diagnostic label. General labels apply to every exercise; misconception
    labels apply only where an exercise lists them in ``target_categories``."""

    model_config = ConfigDict(frozen=True)

    id: str
    name: str
    description: str
    learner_tip: str
    topic: str | None = None
    probe_question: str | None = None


# --------------------------------------------------------------------------
# Requests from the browser
# --------------------------------------------------------------------------

MAX_ANSWER_CHARS = 500
MAX_TEXT_CHARS = 1500


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class StartAttemptRequest(_Request):
    exercise_id: str = Field(min_length=1, max_length=64)
    predicted_output: str = Field(min_length=1, max_length=MAX_ANSWER_CHARS)
    reasoning: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)
    condition: Condition | None = None
    learner_id: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9-]+$")


class FollowUpAnswerRequest(_Request):
    response: str = Field(min_length=1, max_length=MAX_TEXT_CHARS)


# --------------------------------------------------------------------------
# Tutor outputs (LLM or rule-based)
# --------------------------------------------------------------------------


class FollowUpQuestion(BaseModel):
    """Structural schema for a C2 follow-up. Content rules (non-leading, no
    answer leakage) are applied in ``validator.validate_followup``."""

    model_config = ConfigDict(extra="ignore")

    question: str = Field(min_length=10, max_length=300)

    @field_validator("question")
    @classmethod
    def _strip(cls, value: str) -> str:
        return " ".join(value.split())


EvidenceSource = Literal["answer", "reasoning", "followup_response"]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="ignore")

    source: EvidenceSource
    quote: str = Field(min_length=1, max_length=300)
    interpretation: str = Field(min_length=1, max_length=400)


class Diagnosis(BaseModel):
    """Structural schema for a diagnosis. Label and evidence checks that need
    the exercise and attempt live in ``validator.validate_diagnosis``."""

    model_config = ConfigDict(extra="ignore")

    label: str
    confidence: Literal["low", "medium", "high"]
    evidence: list[Evidence] = Field(default_factory=list, max_length=3)
    feedback: str = Field(min_length=1, max_length=700)
