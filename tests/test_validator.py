import pytest

from pytutor.attempts import Attempt
from pytutor.config import Settings
from pytutor.exercises import ExerciseBank
from pytutor.models import Condition
from pytutor.validator import ValidationFailure, validate_diagnosis, validate_followup

BANK = ExerciseBank.from_files(Settings().exercises_path, Settings().categories_path)
EX = BANK.get("loops-02")  # expected output: 10
LABELS = BANK.all_label_ids


def attempt(correct=False, predicted="15", reasoning="It adds 1 to 5 so total is 15", followup=None):
    a = Attempt(exercise_id=EX.id, condition=Condition.C2, predicted_output=predicted,
                reasoning=reasoning, is_correct=correct)
    a.followup_response = followup
    return a


# ---- follow-up questions -------------------------------------------------

def test_good_question_passes():
    q = validate_followup({"question": "Which values does n take during the loop?"}, EX, attempt(), LABELS)
    assert q.question.endswith("?")


@pytest.mark.parametrize("question, reason", [
    ("Which values does n take", "question mark"),
    ("Which values does n take? And when does it stop?", "exactly one question"),
    ("Are you sure range includes 5?", "leading"),
    ("Remember that range stops early, so what is n?", "leading"),
    ("Isn't it true that the loop stops at 4?", "leading"),
    ("Why do you think the output is not 10?", "expected output"),
    ("Could this be a range_bounds issue?", "hidden diagnostic label"),
    ("Is this about range() bounds, do you think?", "hidden diagnostic label"),
    ("", "schema"),
])
def test_bad_questions_are_rejected(question, reason):
    with pytest.raises(ValidationFailure) as info:
        validate_followup({"question": question}, EX, attempt(), LABELS, {"range() bounds"})
    assert any(reason in e for e in info.value.errors), info.value.errors


def test_echoing_a_correct_learners_own_answer_is_allowed():
    validate_followup({"question": "How did you arrive at 10?"}, EX,
                      attempt(correct=True, predicted="10"), LABELS)


def test_missing_question_key_is_rejected():
    with pytest.raises(ValidationFailure):
        validate_followup({"text": "What is n?"}, EX, attempt(), LABELS)


# ---- diagnoses -----------------------------------------------------------

def diag(**overrides):
    base = {
        "label": "range_bounds",
        "confidence": "medium",
        "evidence": [{"source": "reasoning", "quote": "adds 1 to 5", "interpretation": "includes stop"}],
        "feedback": "You treated the stop value as included.",
    }
    return {**base, **overrides}


def check(raw, att=None):
    return validate_diagnosis(raw, EX, att or attempt(), BANK.allowed_labels(EX), LABELS)


def test_valid_diagnosis_passes():
    assert check(diag()).label == "range_bounds"


def test_quote_matching_ignores_case_and_spacing():
    check(diag(evidence=[{"source": "reasoning", "quote": "ADDS 1   to 5", "interpretation": "x"}]))


@pytest.mark.parametrize("raw, reason", [
    (diag(label="boolean_precedence"), "not allowed"),
    (diag(label="correct_understanding"), "contradicts an incorrect"),
    (diag(evidence=[]), "at least one evidence"),
    (diag(evidence=[{"source": "reasoning", "quote": "invented words", "interpretation": "x"}]), "not found verbatim"),
    (diag(evidence=[{"source": "followup_response", "quote": "x", "interpretation": "x"}]), "did not provide"),
    (diag(feedback="This is a range_bounds misconception."), "exposes hidden label"),
    (diag(confidence="very"), "schema"),
])
def test_invalid_diagnoses_are_rejected(raw, reason):
    with pytest.raises(ValidationFailure) as info:
        check(raw)
    assert any(reason in e for e in info.value.errors), info.value.errors


def test_misconception_label_contradicts_correct_answer():
    with pytest.raises(ValidationFailure):
        check(diag(), attempt(correct=True, predicted="10", reasoning="It adds 1 to 5 minus one"))


def test_uncertain_needs_no_evidence():
    assert check(diag(label="uncertain", evidence=[])).label == "uncertain"
