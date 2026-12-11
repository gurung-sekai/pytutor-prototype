"""Validation of tutor outputs before they are used or shown.

Every follow-up question and diagnosis, whether it came from the LLM or the
rule-based backend, passes through here. Anything that fails is rejected with
a ``ValidationFailure`` listing every problem found, so the engine can retry
the model with that feedback or fall back safely.

Checks are deliberately conservative: rejecting a good question costs one
retry, but letting a leading question or a leaked answer through would
compromise the diagnostic stage.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import ValidationError

from pytutor.attempts import Attempt
from pytutor.grading import tokens
from pytutor.models import Diagnosis, Exercise, FollowUpQuestion

# Phrases that judge, hint or lead. Matched case-insensitively on word
# boundaries. Extend this list as you find new failure modes in the logs.
LEADING_PATTERNS: tuple[str, ...] = (
    r"correct(ly)?",
    r"incorrect(ly)?",
    r"wrong",
    r"right answer",
    r"mistake",
    r"are you sure",
    r"actually",
    r"hint",
    r"remember",
    r"don'?t forget",
    r"(isn'?t|doesn'?t|wouldn'?t|shouldn'?t|aren'?t|won'?t) (it|that|this|they)",
    r"the answer",
    r"expected output",
    r"should be",
    r"well done",
    r"good job",
    r"great",
    r"nice",
    r"careful",
)
_LEADING_RE = re.compile(r"\b(" + "|".join(LEADING_PATTERNS) + r")\b", re.IGNORECASE)

CORRECT_LABELS = frozenset({"correct_understanding", "fragile_understanding"})
UNCERTAIN_LABEL = "uncertain"


class ValidationFailure(ValueError):
    """A tutor output broke one or more rules. ``errors`` lists them all."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------


def _normalise(text: str) -> str:
    return " ".join(text.lower().split())


_EDGE_PUNCTUATION = ".,;:?!\"'"


def _word_tokens(text: str) -> list[str]:
    stripped = (t.strip(_EDGE_PUNCTUATION) for t in tokens(text.lower()))
    return [t for t in stripped if t]


def _contains_phrase(haystack: str, needle: str) -> bool:
    """Whole-token containment, ignoring case, layout and edge punctuation."""
    pin = _word_tokens(needle)
    return bool(pin) and f" {' '.join(pin)} " in f" {' '.join(_word_tokens(haystack))} "


def _mentions_hidden_label(text: str, label_ids: set[str], label_names: set[str]) -> str | None:
    lowered = text.lower()
    for label in label_ids:
        if label.lower() in lowered:
            return label
    for name in label_names:
        if _contains_phrase(text, name):
            return name
    return None


# --------------------------------------------------------------------------
# Follow-up questions (C2)
# --------------------------------------------------------------------------


def validate_followup(
    raw: Any,
    exercise: Exercise,
    attempt: Attempt,
    label_ids: set[str],
    label_names: set[str] | None = None,
) -> FollowUpQuestion:
    """Check that a generated follow-up is one targeted, non-leading question
    that reveals neither the answer nor any hidden label."""
    try:
        followup = FollowUpQuestion.model_validate(raw)
    except ValidationError as exc:
        raise ValidationFailure([f"schema: {err['loc']}: {err['msg']}" for err in exc.errors()]) from exc

    q = followup.question
    errors: list[str] = []

    if not q.endswith("?"):
        errors.append("question must end with a question mark")
    if q.count("?") != 1:
        errors.append("must contain exactly one question")
    if match := _LEADING_RE.search(q):
        errors.append(f"leading or evaluative phrase: '{match.group(0)}'")

    # Answer leakage: the question may echo the learner's own prediction, but
    # must not introduce the expected output when the learner did not give it.
    if not attempt.is_correct and _contains_phrase(q, exercise.expected_output):
        errors.append("question reveals the expected output")

    if hit := _mentions_hidden_label(q, label_ids, label_names or set()):
        errors.append(f"question mentions a hidden diagnostic label: '{hit}'")

    if errors:
        raise ValidationFailure(errors)
    return followup


# --------------------------------------------------------------------------
# Diagnoses
# --------------------------------------------------------------------------


def validate_diagnosis(
    raw: Any,
    exercise: Exercise,
    attempt: Attempt,
    allowed_labels: list[str],
    label_ids: set[str],
) -> Diagnosis:
    """Check label, evidence and feedback of a diagnosis against the attempt."""
    try:
        diagnosis = Diagnosis.model_validate(raw)
    except ValidationError as exc:
        raise ValidationFailure([f"schema: {err['loc']}: {err['msg']}" for err in exc.errors()]) from exc

    errors: list[str] = []

    # 1. Label must be one this exercise permits.
    if diagnosis.label not in allowed_labels:
        errors.append(f"label '{diagnosis.label}' is not allowed for this exercise")

    # 2. Label must be consistent with the (server-computed) correctness.
    if attempt.is_correct and diagnosis.label not in CORRECT_LABELS | {UNCERTAIN_LABEL}:
        errors.append(f"label '{diagnosis.label}' contradicts a correct prediction")
    if not attempt.is_correct and diagnosis.label in CORRECT_LABELS:
        errors.append(f"label '{diagnosis.label}' contradicts an incorrect prediction")

    # 3. Evidence: required unless uncertain, and every quote must be real.
    if diagnosis.label != UNCERTAIN_LABEL and not diagnosis.evidence:
        errors.append("a non-uncertain diagnosis needs at least one evidence item")
    texts = attempt.learner_texts()
    for i, item in enumerate(diagnosis.evidence):
        source_text = texts.get(item.source)
        if source_text is None:
            errors.append(f"evidence[{i}] cites '{item.source}', which the learner did not provide")
        elif _normalise(item.quote) not in _normalise(source_text):
            errors.append(f"evidence[{i}] quote is not found verbatim in the learner's {item.source}")

    # 4. Learner-facing feedback must not expose hidden labels.
    if hit := _mentions_hidden_label(diagnosis.feedback, label_ids, set()):
        errors.append(f"feedback exposes hidden label '{hit}'")

    if errors:
        raise ValidationFailure(errors)
    return diagnosis
