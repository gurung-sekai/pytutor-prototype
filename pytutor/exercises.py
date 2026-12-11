"""Loading and querying the exercise bank and diagnostic categories.

Content is validated on load (Pydantic schemas plus cross-reference checks),
so a typo in ``data/*.json`` fails fast at start-up rather than mid-session.
"""

from __future__ import annotations

import json
from pathlib import Path

from pytutor.models import Category, Exercise


class ContentError(ValueError):
    """Raised when exercise or category data is malformed or inconsistent."""


class ExerciseBank:
    def __init__(self, exercises: list[Exercise], categories: list[Category], general_ids: set[str]):
        self._exercises = {ex.id: ex for ex in exercises}
        self._order = [ex.id for ex in exercises]
        self._categories = {cat.id: cat for cat in categories}
        self._general_ids = general_ids
        self._check_references()

    # -- construction -----------------------------------------------------

    @classmethod
    def from_files(cls, exercises_path: Path, categories_path: Path) -> "ExerciseBank":
        try:
            raw_ex = json.loads(Path(exercises_path).read_text(encoding="utf-8"))
            raw_cat = json.loads(Path(categories_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ContentError(f"Could not read content files: {exc}") from exc

        exercises = [Exercise.model_validate(item) for item in raw_ex["exercises"]]
        general = [Category.model_validate(item) for item in raw_cat["general"]]
        misconceptions = [Category.model_validate(item) for item in raw_cat["misconceptions"]]
        return cls(exercises, general + misconceptions, {c.id for c in general})

    def limited(self, limit: int | None) -> "ExerciseBank":
        """A bank with only the first ``limit`` exercises, in file order.

        Exercises past the limit are neither listed nor retrievable by id."""
        if limit is None or limit >= len(self._order):
            return self
        kept = [self._exercises[i] for i in self._order[:limit]]
        return ExerciseBank(kept, list(self._categories.values()), self._general_ids)

    def _check_references(self) -> None:
        if len(self._exercises) != len(self._order):
            raise ContentError("Duplicate exercise ids in exercise data.")
        for ex in self._exercises.values():
            for cat_id in ex.target_categories:
                if cat_id not in self._categories or cat_id in self._general_ids:
                    raise ContentError(f"{ex.id}: unknown misconception category '{cat_id}'.")
            for wrong in ex.common_wrong_answers:
                if wrong.category not in self.allowed_labels(ex):
                    raise ContentError(
                        f"{ex.id}: wrong answer '{wrong.output}' uses label '{wrong.category}', "
                        "which is not in target_categories."
                    )

    # -- queries ----------------------------------------------------------

    def get(self, exercise_id: str) -> Exercise | None:
        return self._exercises.get(exercise_id)

    def all(self) -> list[Exercise]:
        return [self._exercises[i] for i in self._order]

    def category(self, category_id: str) -> Category | None:
        return self._categories.get(category_id)

    def allowed_labels(self, exercise: Exercise) -> list[str]:
        """Labels a diagnosis may use for this exercise: its own target
        misconceptions plus the general labels (correct, uncertain, ...)."""
        return list(exercise.target_categories) + sorted(self._general_ids)

    def label_options(self, exercise: Exercise) -> list[Category]:
        return [self._categories[label] for label in self.allowed_labels(exercise)]

    @property
    def all_label_ids(self) -> set[str]:
        return set(self._categories)
