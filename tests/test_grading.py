from pytutor.config import Settings
from pytutor.exercises import ExerciseBank
from pytutor.grading import is_correct, match_wrong_answer

BANK = ExerciseBank.from_files(Settings().exercises_path, Settings().categories_path)
LOOPS_01 = BANK.get("loops-01")  # prints 0, 1, 2 on separate lines


def test_exact_layout_is_correct():
    assert is_correct("0\n1\n2", LOOPS_01)


def test_values_on_one_line_are_accepted():
    assert is_correct("0 1 2", LOOPS_01)
    assert is_correct("  0\n1   2\n\n", LOOPS_01)


def test_wrong_values_are_rejected():
    assert not is_correct("0 1 2 3", LOOPS_01)
    assert not is_correct("012", LOOPS_01)


def test_known_wrong_answer_maps_to_misconception():
    assert match_wrong_answer("0\n1\n2\n3", LOOPS_01) == "range_bounds"
    assert match_wrong_answer("banana", LOOPS_01) is None
