"""The diagnostic engine: orchestrates one learning flow per attempt.

Flow for every exercise attempt::

    learner submits prediction + reasoning
        |
        |-- C0 --------------------------------------> diagnose -> record -> result
        |-- C1 -> fixed question  -> learner reply --> diagnose -> record -> result
        '-- C2 -> targeted question -> learner reply -> diagnose -> record -> result

Correctness, the expected output and the explanation are only released in the
final ``result``, which is built *after* the diagnosis has been written to the
interaction log.

Question generation and diagnosis are delegated to a ``TutorBackend``. The
primary backend is the Groq LLM; the ``RuleBasedBackend`` is used when no API
key is configured and as an automatic fallback whenever the LLM errors or its
output fails validation twice. Every output from either backend is validated.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Protocol, TypeVar

from pytutor import grading, prompts
from pytutor.attempts import Attempt, AttemptStore
from pytutor.config import Settings
from pytutor.exercises import ExerciseBank
from pytutor.interaction_log import InteractionLogger
from pytutor.llm_client import LLMClient, LLMError
from pytutor.models import (
    Condition,
    Diagnosis,
    Evidence,
    Exercise,
    FollowUpQuestion,
    Stage,
    StartAttemptRequest,
)
from pytutor.validator import ValidationFailure, validate_diagnosis, validate_followup

logger = logging.getLogger(__name__)
T = TypeVar("T")


# --------------------------------------------------------------------------
# Errors surfaced to the web layer
# --------------------------------------------------------------------------


class TutorError(Exception):
    status_code = 400


class UnknownExercise(TutorError):
    status_code = 404


class UnknownAttempt(TutorError):
    status_code = 404


class InvalidStage(TutorError):
    status_code = 409


# --------------------------------------------------------------------------
# Backends
# --------------------------------------------------------------------------


class TutorBackend(Protocol):
    name: str

    def generate_followup(self, exercise: Exercise, attempt: Attempt) -> FollowUpQuestion: ...

    def diagnose(self, exercise: Exercise, attempt: Attempt) -> Diagnosis: ...


_UNSURE_WORDS = ("guess", "not sure", "no idea", "dunno", "idk", "don't know", "unsure")


_UNDERSTANDING_BY_LABEL = {
    "correct_understanding": "secure",
    "careless_slip": "slip",
    "fragile_understanding": "developing",
    "uncertain": "unclear",
}


def _understanding(label: str) -> str:
    """Map a diagnosis label to one of five public tiers (never the label itself).

    Topic misconceptions and ``unclassified_misconception`` all map to
    ``"misconception"``.
    """
    return _UNDERSTANDING_BY_LABEL.get(label, "misconception")


class RuleBasedBackend:
    """Deterministic backend driven entirely by the exercise data.

    * Follow-ups: the probe question of the misconception the learner's answer
      matches, otherwise the exercise's own authored probe question.
    * Diagnoses: known wrong answers map to their misconception; correct
      answers are split into secure vs. fragile by a simple reasoning check.

    It is intentionally simple: a transparent baseline, an offline mode for
    development, and a safety net when the LLM is unavailable.
    """

    name = "rules"

    def __init__(self, bank: ExerciseBank):
        self._bank = bank

    def generate_followup(self, exercise: Exercise, attempt: Attempt) -> FollowUpQuestion:
        label = grading.match_wrong_answer(attempt.predicted_output, exercise)
        category = self._bank.category(label) if label else None
        question = category.probe_question if category and category.probe_question else exercise.probe_question
        return FollowUpQuestion(question=question)

    def diagnose(self, exercise: Exercise, attempt: Attempt) -> Diagnosis:
        answer_quote = attempt.predicted_output[:300]
        reasoning_quote = attempt.reasoning[:300]
        sounds_unsure = any(w in attempt.reasoning.lower() for w in _UNSURE_WORDS)

        if attempt.is_correct:
            if sounds_unsure or len(attempt.reasoning.split()) < 4:
                return self._make("fragile_understanding", "low", "reasoning", reasoning_quote,
                                  "Correct output, but the reasoning is brief or tentative.")
            return self._make("correct_understanding", "medium", "answer", answer_quote,
                              "Prediction matches the program's output.")

        label = grading.match_wrong_answer(attempt.predicted_output, exercise)
        if label:
            return self._make(label, "medium", "answer", answer_quote,
                              "This prediction is a common symptom of this misconception.")
        if any(w in attempt.predicted_output.lower() for w in _UNSURE_WORDS):
            return self._make("uncertain", "low", None, "", "")
        return self._make("unclassified_misconception", "low", "answer", answer_quote,
                          "Incorrect prediction that does not match a known pattern.")

    def _make(self, label: str, confidence: str, source: str | None, quote: str, note: str) -> Diagnosis:
        evidence = [Evidence(source=source, quote=quote, interpretation=note)] if source else []
        category = self._bank.category(label)
        is_misconception = category is not None and category.topic is not None
        feedback = (
            "Your prediction suggests a slightly different picture of how this program runs. "
            "Compare your reasoning with the explanation below to see where they part ways."
            if is_misconception
            else category.learner_tip
        )
        return Diagnosis(label=label, confidence=confidence, evidence=evidence, feedback=feedback)


class LLMBackend:
    """Groq-backed backend: prompts the model, validates, retries with feedback."""

    name = "llm"

    def __init__(self, client: LLMClient, bank: ExerciseBank, max_attempts: int = 2):
        self._client = client
        self._bank = bank
        self._max_attempts = max(1, max_attempts)

    @property
    def model(self) -> str:
        return self._client.model

    def generate_followup(self, exercise: Exercise, attempt: Attempt) -> FollowUpQuestion:
        options = self._bank.label_options(exercise)
        user = prompts.followup_user_prompt(exercise, attempt, options)
        return self._call_validated(
            prompts.FOLLOWUP_SYSTEM,
            user,
            lambda raw: validate_followup(
                raw, exercise, attempt, self._bank.all_label_ids, {c.name for c in options}
            ),
        )

    def diagnose(self, exercise: Exercise, attempt: Attempt) -> Diagnosis:
        options = self._bank.label_options(exercise)
        user = prompts.diagnosis_user_prompt(exercise, attempt, options)
        return self._call_validated(
            prompts.DIAGNOSIS_SYSTEM,
            user,
            lambda raw: validate_diagnosis(
                raw, exercise, attempt, self._bank.allowed_labels(exercise), self._bank.all_label_ids
            ),
        )

    def _call_validated(self, system: str, user: str, validate: Callable[[Any], T]) -> T:
        errors: list[str] = []
        for _ in range(self._max_attempts):
            prompt = user + (prompts.retry_suffix(errors) if errors else "")
            raw = self._client.complete_json(system, prompt)
            try:
                return validate(raw)
            except ValidationFailure as failure:
                errors = failure.errors
                logger.info("LLM output rejected: %s", errors)
        raise ValidationFailure(errors)


# --------------------------------------------------------------------------
# Engine
# --------------------------------------------------------------------------


@dataclass
class TutorTurn:
    """What the browser receives after each learner action."""

    attempt_id: str
    stage: Stage
    followup_question: str | None = None
    result: dict | None = None

    def to_dict(self) -> dict:
        data: dict[str, Any] = {"attempt_id": self.attempt_id, "stage": self.stage.value}
        if self.followup_question is not None:
            data["followup"] = {"question": self.followup_question}
        if self.result is not None:
            data["result"] = self.result
        return data


class DiagnosticEngine:
    def __init__(
        self,
        bank: ExerciseBank,
        store: AttemptStore,
        log: InteractionLogger,
        settings: Settings,
        primary: TutorBackend,
        fallback: RuleBasedBackend,
    ):
        self.bank = bank
        self.store = store
        self.log = log
        self.settings = settings
        self.primary = primary
        self.fallback = fallback

    # -- public API ---------------------------------------------------------

    def start_attempt(self, request: StartAttemptRequest) -> TutorTurn:
        exercise = self._exercise(request.exercise_id)
        condition = self._resolve_condition(request.condition)
        attempt = Attempt(
            exercise_id=exercise.id,
            condition=condition,
            predicted_output=request.predicted_output,
            reasoning=request.reasoning,
            is_correct=grading.is_correct(request.predicted_output, exercise),
            learner_id=request.learner_id,
        )
        self.store.add(attempt)
        self.log.record(
            "attempt_started",
            attempt_id=attempt.id,
            learner_id=attempt.learner_id,
            exercise_id=exercise.id,
            condition=condition.value,
            predicted_output=attempt.predicted_output,
            reasoning=attempt.reasoning,
            is_correct=attempt.is_correct,
        )

        if not condition.has_followup:
            return self._finish(exercise, attempt)

        if condition is Condition.C1:
            question, source = self.settings.c1_question, "fixed"
        else:
            followup, source = self._with_fallback("followup", exercise, attempt)
            question = followup.question

        attempt.followup_question, attempt.followup_source = question, source
        self.log.record("followup_asked", attempt_id=attempt.id, question=question, source=source)
        return TutorTurn(attempt.id, Stage.AWAITING_FOLLOWUP, followup_question=question)

    def answer_followup(self, attempt_id: str, response: str) -> TutorTurn:
        attempt = self.store.get(attempt_id)
        if attempt is None:
            raise UnknownAttempt("This attempt has expired. Please submit your answer again.")
        if not attempt.condition.has_followup or attempt.stage is not Stage.AWAITING_FOLLOWUP:
            raise InvalidStage("This attempt is not waiting for a follow-up response.")

        attempt.followup_response = response
        self.log.record("followup_answered", attempt_id=attempt.id, response=response)
        return self._finish(self._exercise(attempt.exercise_id), attempt)

    # -- internals ----------------------------------------------------------

    def _finish(self, exercise: Exercise, attempt: Attempt) -> TutorTurn:
        diagnosis, source = self._with_fallback("diagnosis", exercise, attempt)
        attempt.diagnosis, attempt.diagnosis_source = diagnosis, source

        # Record first. If this raises, no result (and no answer) is released
        # and the attempt stays open so the learner can retry.
        self.log.record(
            "diagnosis_recorded",
            attempt_id=attempt.id,
            exercise_id=exercise.id,
            condition=attempt.condition.value,
            source=source,
            model=getattr(self.primary, "model", None) if source == "llm" else None,
            **diagnosis.model_dump(),
        )
        attempt.stage = Stage.COMPLETE
        return TutorTurn(attempt.id, Stage.COMPLETE, result=self._result(exercise, attempt, diagnosis))

    def _with_fallback(self, task: str, exercise: Exercise, attempt: Attempt) -> tuple[Any, str]:
        """Run ``task`` on the primary backend, falling back to rules on failure."""
        backends = [self.primary] if self.primary is self.fallback else [self.primary, self.fallback]
        last_errors: list[str] = []
        for backend in backends:
            method = backend.generate_followup if task == "followup" else backend.diagnose
            try:
                output = method(exercise, attempt)
                # Rule-based output goes through the same validator as LLM output.
                if backend is self.fallback:
                    self._validate(task, output, exercise, attempt)
                source = backend.name if not last_errors else "fallback"
                return output, source
            except (LLMError, ValidationFailure) as exc:
                last_errors = getattr(exc, "errors", None) or [str(exc)]
                self.log.record("backend_failed", attempt_id=attempt.id, task=task,
                                backend=backend.name, errors=last_errors)
        raise TutorError(f"Could not complete {task}: {last_errors}")

    def _validate(self, task: str, output: Any, exercise: Exercise, attempt: Attempt) -> None:
        if task == "followup":
            validate_followup(output.model_dump(), exercise, attempt, self.bank.all_label_ids)
        else:
            validate_diagnosis(output.model_dump(), exercise, attempt,
                               self.bank.allowed_labels(exercise), self.bank.all_label_ids)

    def _result(self, exercise: Exercise, attempt: Attempt, diagnosis: Diagnosis) -> dict:
        category = self.bank.category(diagnosis.label)
        result = {
            "is_correct": attempt.is_correct,
            "your_answer": attempt.predicted_output,
            "expected_output": exercise.expected_output,
            "explanation": exercise.explanation,
            "feedback": diagnosis.feedback,
            # A concept reminder only when a specific misconception was found.
            "key_idea": category.learner_tip if category and category.topic else None,
            # Coarse, learner-facing signals for the feedback report. Values are
            # deliberately not label ids, so hidden-label isolation still holds.
            "understanding": _understanding(diagnosis.label),
            "focus_area": category.name if category and category.topic else None,
        }
        if self.settings.show_diagnosis_labels:  # developer-only switch
            result["diagnosis"] = {"label": diagnosis.label, "confidence": diagnosis.confidence,
                                   "source": attempt.diagnosis_source}
        return result

    def _exercise(self, exercise_id: str) -> Exercise:
        exercise = self.bank.get(exercise_id)
        if exercise is None:
            raise UnknownExercise(f"No exercise with id '{exercise_id}'.")
        return exercise

    def _resolve_condition(self, requested: Condition | None) -> Condition:
        if requested and self.settings.allow_condition_switch:
            return requested
        return self.settings.default_condition
