"""Regression checks on the authored exercise data.

Note: this runs the *authored* exercise programs (trusted repository content)
in a subprocess to confirm each expected_output. Learner input is never
executed anywhere in the application.
"""

import subprocess
import sys

import pytest

from pytutor.attempts import Attempt
from pytutor.config import Settings
from pytutor.exercises import ExerciseBank
from pytutor.grading import is_correct
from pytutor.models import Condition
from pytutor.validator import validate_followup

BANK = ExerciseBank.from_files(Settings().exercises_path, Settings().categories_path)
EXERCISES = BANK.all()


def _wrong_attempt(exercise_id: str) -> Attempt:
    return Attempt(exercise_id=exercise_id, condition=Condition.C2, predicted_output="?",
                   reasoning="r", is_correct=False)


def test_bank_has_both_topics():
    assert {ex.topic for ex in EXERCISES} == {"loops", "conditionals"}


@pytest.mark.parametrize("exercise", EXERCISES, ids=lambda e: e.id)
def test_expected_output_matches_real_python(exercise):
    run = subprocess.run([sys.executable, "-I", "-c", exercise.code],
                         capture_output=True, text=True, timeout=10, check=True)
    assert run.stdout.strip() == exercise.expected_output


@pytest.mark.parametrize("exercise", EXERCISES, ids=lambda e: e.id)
def test_known_wrong_answers_are_wrong(exercise):
    for wrong in exercise.common_wrong_answers:
        assert not is_correct(wrong.output, exercise), wrong.output


@pytest.mark.parametrize("exercise", EXERCISES, ids=lambda e: e.id)
def test_authored_probe_questions_pass_validation(exercise):
    attempt = _wrong_attempt(exercise.id)
    validate_followup({"question": exercise.probe_question}, exercise, attempt, BANK.all_label_ids)
    for label in exercise.target_categories:
        probe = BANK.category(label).probe_question
        validate_followup({"question": probe}, exercise, attempt, BANK.all_label_ids)
