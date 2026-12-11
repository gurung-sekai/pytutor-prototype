"""Comparing a learner's predicted output with the expected output.

No code is ever executed here: the expected output is authored in the
exercise data, and the learner's prediction is treated purely as text.

Design choice: predictions are compared as a sequence of whitespace-separated
tokens. A learner who types ``0 1 2`` for output printed on three lines has the
right *values*, and the diagnostic interest of this tutor is in their mental
model of control flow, not their layout. Swap ``tokens`` for a stricter
comparison if layout matters for a future exercise type.
"""

from __future__ import annotations

from pytutor.models import Exercise


def tokens(text: str) -> list[str]:
    return text.split()


def is_correct(prediction: str, exercise: Exercise) -> bool:
    return tokens(prediction) == tokens(exercise.expected_output)


def match_wrong_answer(prediction: str, exercise: Exercise) -> str | None:
    """Return the misconception label of a known wrong answer, if the
    prediction matches one."""
    predicted = tokens(prediction)
    for wrong in exercise.common_wrong_answers:
        if tokens(wrong.output) == predicted:
            return wrong.category
    return None
