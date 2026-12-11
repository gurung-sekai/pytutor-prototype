"""Server-side state for an in-progress attempt.

The browser only ever holds an opaque ``attempt_id``; everything diagnostic
(correctness, labels, the question's provenance) stays here. The store is
in-memory, which is fine for a single-process prototype. Replace
``AttemptStore`` with a database-backed class of the same interface when the
full application needs persistence or multiple workers.
"""

from __future__ import annotations

import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timezone

from pytutor.models import Condition, Diagnosis, Stage


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class Attempt:
    exercise_id: str
    condition: Condition
    predicted_output: str
    reasoning: str
    is_correct: bool
    learner_id: str | None = None
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created_at: str = field(default_factory=utc_now)
    stage: Stage = Stage.AWAITING_FOLLOWUP

    followup_question: str | None = None
    followup_source: str | None = None  # "fixed" | "llm" | "rules" | "fallback"
    followup_response: str | None = None

    diagnosis: Diagnosis | None = None
    diagnosis_source: str | None = None

    def learner_texts(self) -> dict[str, str]:
        """Learner-written text, keyed by the evidence ``source`` names."""
        texts = {"answer": self.predicted_output, "reasoning": self.reasoning}
        if self.followup_response:
            texts["followup_response"] = self.followup_response
        return texts


class AttemptStore:
    """Thread-safe, size-bounded in-memory store (oldest entries evicted)."""

    def __init__(self, max_items: int = 5000):
        self._items: OrderedDict[str, Attempt] = OrderedDict()
        self._lock = threading.Lock()
        self._max_items = max_items

    def add(self, attempt: Attempt) -> None:
        with self._lock:
            self._items[attempt.id] = attempt
            while len(self._items) > self._max_items:
                self._items.popitem(last=False)

    def get(self, attempt_id: str) -> Attempt | None:
        with self._lock:
            return self._items.get(attempt_id)
