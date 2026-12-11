"""Flask application: routes, request handling and wiring.

``create_app`` is an application factory so tests (and future deployments) can
inject their own settings or LLM client. Routes are thin: they parse and
validate the request, call the ``DiagnosticEngine`` and serialise its reply.
"""

from __future__ import annotations

import logging

from flask import Flask, jsonify, render_template, request
from pydantic import ValidationError

from pytutor.attempts import AttemptStore
from pytutor.config import Settings
from pytutor.exercises import ExerciseBank
from pytutor.interaction_log import InteractionLogger
from pytutor.llm_client import GroqLLMClient, LLMClient
from pytutor.models import Condition, FollowUpAnswerRequest, StartAttemptRequest
from pytutor.tutor import DiagnosticEngine, LLMBackend, RuleBasedBackend, TutorError

logger = logging.getLogger(__name__)

_FIELD_NAMES = {
    "predicted_output": "your predicted output",
    "reasoning": "your reasoning",
    "response": "your response",
}


def build_engine(settings: Settings, llm_client: LLMClient | None = None) -> DiagnosticEngine:
    """Wire the engine's dependencies from settings."""
    bank = ExerciseBank.from_files(settings.exercises_path, settings.categories_path)
    bank = bank.limited(settings.exercise_limit)
    rules = RuleBasedBackend(bank)
    primary = rules
    if llm_client is None and settings.uses_groq:
        llm_client = GroqLLMClient(
            api_key=settings.groq_api_key or "",
            model=settings.model,
            temperature=settings.temperature,
            timeout=settings.llm_timeout_seconds,
        )
    if llm_client is not None:
        primary = LLMBackend(llm_client, bank, settings.llm_max_attempts)
    return DiagnosticEngine(bank, AttemptStore(), InteractionLogger(settings.log_path), settings, primary, rules)


def _friendly_validation_message(exc: ValidationError) -> str:
    first = exc.errors()[0]
    field = str(first["loc"][-1]) if first.get("loc") else "request"
    label = _FIELD_NAMES.get(field, field)
    if first["type"] == "string_too_short":
        return f"Please add {label} before submitting."
    if first["type"] == "string_too_long":
        return f"{label.capitalize()} is too long. Please shorten it."
    return f"Invalid {label}: {first['msg']}."


def create_app(settings: Settings | None = None, llm_client: LLMClient | None = None) -> Flask:
    settings = settings or Settings.from_env()
    app = Flask(__name__)
    app.config["JSON_SORT_KEYS"] = False
    engine = build_engine(settings, llm_client)
    app.extensions["pytutor_engine"] = engine

    # -- pages --------------------------------------------------------------

    @app.get("/")
    def index():
        return render_template("index.html")

    # -- API ----------------------------------------------------------------

    @app.get("/api/config")
    def config():
        return jsonify(
            default_condition=settings.default_condition.value,
            allow_condition_switch=settings.allow_condition_switch,
            conditions=[c.value for c in Condition],
            tutor_mode="groq" if isinstance(engine.primary, LLMBackend) else "offline",
        )

    @app.get("/api/exercises")
    def list_exercises():
        return jsonify(exercises=[ex.summary_view() for ex in engine.bank.all()])

    @app.get("/api/exercises/<exercise_id>")
    def get_exercise(exercise_id: str):
        exercise = engine.bank.get(exercise_id)
        if exercise is None:
            return jsonify(error="Exercise not found."), 404
        return jsonify(exercise=exercise.public_view())

    @app.post("/api/attempts")
    def start_attempt():
        body = StartAttemptRequest.model_validate(request.get_json(silent=True) or {})
        return jsonify(engine.start_attempt(body).to_dict()), 201

    @app.post("/api/attempts/<attempt_id>/followup")
    def answer_followup(attempt_id: str):
        body = FollowUpAnswerRequest.model_validate(request.get_json(silent=True) or {})
        return jsonify(engine.answer_followup(attempt_id, body.response).to_dict())

    # -- errors -------------------------------------------------------------

    @app.errorhandler(ValidationError)
    def handle_bad_request(exc: ValidationError):
        return jsonify(error=_friendly_validation_message(exc)), 422

    @app.errorhandler(TutorError)
    def handle_tutor_error(exc: TutorError):
        return jsonify(error=str(exc)), exc.status_code

    @app.errorhandler(OSError)
    def handle_storage_error(exc: OSError):
        logger.exception("Could not write interaction log")
        return jsonify(error="Your response could not be saved. Please try again."), 503

    @app.after_request
    def security_headers(response):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'",
        )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    return app
