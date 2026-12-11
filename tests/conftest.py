"""Shared fixtures. Every test gets an isolated log file and, by default, the
offline rule-based tutor, so the suite never calls the network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pytutor import create_app
from pytutor.config import PROJECT_ROOT, Settings
from pytutor.models import Condition

HIDDEN_FIELDS = ("expected_output", "explanation", "target_categories", "common_wrong_answers", "probe_question")


class FakeLLM:
    """Scripted stand-in for GroqLLMClient. Each call pops the next reply;
    an Exception instance in the script is raised instead of returned."""

    model = "fake-model"

    def __init__(self, replies: list[Any]):
        self.replies = list(replies)
        self.calls: list[tuple[str, str]] = []

    def complete_json(self, system: str, user: str) -> dict:
        self.calls.append((system, user))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        llm_mode="offline",
        default_condition=Condition.C2,
        log_path=tmp_path / "interactions.jsonl",
        exercises_path=PROJECT_ROOT / "data" / "exercises.json",
        categories_path=PROJECT_ROOT / "data" / "categories.json",
    )


@pytest.fixture
def make_client(settings: Settings):
    def _make(llm=None, **overrides):
        app = create_app(Settings(**{**settings.__dict__, **overrides}), llm_client=llm)
        app.testing = True
        return app.test_client()

    return _make


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def read_log(settings: Settings):
    def _read() -> list[dict]:
        if not settings.log_path.exists():
            return []
        return [json.loads(line) for line in settings.log_path.read_text().splitlines() if line]

    return _read


def submit(client, exercise_id="loops-01", predicted="0 1 2 3", reasoning="range goes up to and includes 3",
           condition="C2"):
    return client.post("/api/attempts", json={
        "exercise_id": exercise_id, "predicted_output": predicted,
        "reasoning": reasoning, "condition": condition,
    })
