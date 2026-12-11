# PyTutor V2

An output-prediction Python tutor. Learners read a short program about **loops** or
**conditionals**, predict its output, explain their reasoning, and answer one follow-up
question from the tutor. Only then do they see whether they were right, together with an
explanation and feedback aimed at their specific reasoning.

V2 replaces PyTutor Mini's interface with a three-panel workspace (instructions, code
and answers, interactive tutor). It keeps the original stack and the three diagnostic
modes.

![Workspace after a completed attempt](docs/screenshots/result.png)

Design notes for the current interface are in [docs/ui-redesign.md](docs/ui-redesign.md).

---

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

cp .env.example .env               # optional: add GROQ_API_KEY
python run.py                      # http://127.0.0.1:5000
pytest                             # 98 tests, no network needed
```

Without a `GROQ_API_KEY` the app runs in **offline mode**. Follow-up questions and
diagnoses then come from a deterministic rule-based backend, and the header shows
"Offline tutor". This is all you need for UI work and for running the tests.

---

## Architecture

```
Browser UI ──JSON──▶ Flask ─────────▶ Diagnostic engine ─────▶ Groq API
HTML/CSS/JS          app.py           tutor.py                  llm_client.py
                                       │  ├─ validator.py   (every output checked)
                                       │  ├─ prompts.py
                                       │  └─ RuleBasedBackend (offline + fallback)
                                       ├─ exercises.py ◀── data/*.json
                                       ├─ attempts.py     (server-side attempt state)
                                       └─ interaction_log.py ──▶ logs/interactions.jsonl
```

| Module | Responsibility |
| --- | --- |
| `pytutor/app.py` | Application factory, routes, request validation, error handlers, security headers. Routes are thin. |
| `pytutor/tutor.py` | `DiagnosticEngine` runs the C0/C1/C2 flow. Also holds the `LLMBackend` and `RuleBasedBackend`, which share one interface. |
| `pytutor/llm_client.py` | `GroqLLMClient` (GPT-OSS 120B, temperature 0.2, JSON mode). The rest of the code depends only on the `LLMClient` protocol. |
| `pytutor/validator.py` | Rejects leading or multi-part questions, answer leakage, unknown labels, labels that contradict correctness, invented evidence quotes and labels exposed in feedback. |
| `pytutor/prompts.py` | Prompt templates, kept separate from control flow so you can iterate on them freely. |
| `pytutor/models.py` | Pydantic models for content, requests and tutor outputs, plus the `Condition` and `Stage` enums. |
| `pytutor/exercises.py` | Loads and cross-checks `data/exercises.json` and `data/categories.json`. |
| `pytutor/grading.py` | Compares a prediction with the expected output as text. Nothing is ever executed. |
| `pytutor/attempts.py` | In-memory, thread-safe attempt store. |
| `pytutor/interaction_log.py` | Append-only JSONL research log. |
| `pytutor/static/js/` | `app.js` (state machine), `api.js`, `thread.js` (tutor panel), `highlight.js` (Python highlighter), `progress.js`. ES modules with no build step. |

### One learning flow

```
POST /api/attempts {exercise_id, predicted_output, reasoning, condition?, learner_id?}
  C0 ─▶ diagnose ─▶ log ─▶ {stage: "complete", result}
  C1 ─▶ fixed question ─────▶ {stage: "awaiting_followup", followup: {question}}
  C2 ─▶ targeted question ──▶ {stage: "awaiting_followup", followup: {question}}

POST /api/attempts/<id>/followup {response}
  ─▶ diagnose ─▶ log "diagnosis_recorded" ─▶ {stage: "complete", result}
```

`result` contains `is_correct`, `your_answer`, `expected_output`, `explanation`,
`feedback` and `key_idea`. It is built **only after** the diagnosis has been written to
the log. If that write fails, the API returns 503 with no result and the learner can
resend.

Other endpoints: `GET /api/config`, `GET /api/exercises`, `GET /api/exercises/<id>`.

### Diagnostic modes

| Mode | Follow-up | Source |
| --- | --- | --- |
| C0 | none | n/a |
| C1 | one fixed question | `PYTUTOR_C1_QUESTION` (generic, works for every exercise) |
| C2 | one targeted, non-leading question | LLM. Offline: probe question of the matched misconception, else the exercise's own probe |

C2 is the default. While `PYTUTOR_ALLOW_CONDITION_SWITCH=true`, a selector in the header
lets you switch modes for testing. Turn it off for real learners and the server will
ignore any condition the browser sends.

### Hidden-label isolation

- `Exercise.public_view()` uses an allow-list, so a field you add to the data later stays hidden by default.
- Responses before completion contain only `attempt_id`, `stage` and the question. Tests assert this for every label id.
- Diagnosis labels are logged but never sent to the browser, even in the final result. The exception is `PYTUTOR_SHOW_DIAGNOSIS_LABELS=true`, a developer setting that adds the label to the final result only.
- The validator stops label ids or names from appearing in questions or feedback.
- The API key is read only in `llm_client.py`. A test checks it never appears in any response.

### LLM reliability

Every LLM output is validated. If validation fails, the model is asked once more and
told exactly what was wrong. If it fails again, or the API errors or times out, the
engine falls back to the rule-based backend. That fallback output goes through the same
validator, and the log records `source: "fallback"` and a `backend_failed` event with
the reasons. A learner never sees an API error mid-flow.

---

## Configuration

Settings come from environment variables (or `.env`). See `.env.example`.

| Variable | Default | Notes |
| --- | --- | --- |
| `GROQ_API_KEY` | none | Enables the LLM backend when `PYTUTOR_LLM_MODE=auto`. |
| `PYTUTOR_MODEL` | `openai/gpt-oss-120b` | Groq model id. |
| `PYTUTOR_TEMPERATURE` | `0.2` | Kept from V1. |
| `PYTUTOR_LLM_MODE` | `auto` | `auto`, `groq` or `offline`. |
| `PYTUTOR_LLM_MAX_ATTEMPTS` | `2` | Tries per task before falling back. |
| `PYTUTOR_DEFAULT_CONDITION` | `C2` | `C0`, `C1` or `C2`. |
| `PYTUTOR_ALLOW_CONDITION_SWITCH` | `true` | Shows the mode selector and honours `condition` from the browser. |
| `PYTUTOR_SHOW_DIAGNOSIS_LABELS` | `false` | Developer only. |
| `PYTUTOR_LOG_PATH` | `logs/interactions.jsonl` | |
| `PYTUTOR_EXERCISE_LIMIT` | `3` | Serve only the first N exercises. Leave empty or `0` for all 12. |

## Content

**Exercises** live in `data/exercises.json`. To add one, append an object like this:

```json
{
  "id": "loops-08", "title": "…", "topic": "loops", "difficulty": "core",
  "instructions": "Neutral description of the program (no hints).",
  "code": "for i in range(2):\n    print(i)\n",
  "expected_output": "0\n1",
  "explanation": "Shown only after diagnosis.",
  "target_categories": ["range_bounds"],
  "common_wrong_answers": [{"output": "0 1 2", "category": "range_bounds"}],
  "probe_question": "A non-leading question ending in a single question mark?"
}
```

The tests run each authored program in a subprocess and check that `expected_output` is
right. They also check that wrong answers really are wrong and that every probe question
passes the validator. Run `pytest` after editing content.

**Categories** live in `data/categories.json`. *General* labels (`correct_understanding`,
`fragile_understanding`, `careless_slip`, `unclassified_misconception`, `uncertain`)
apply everywhere. *Misconception* labels apply only to the exercises that list them.

The log is one JSON object per line: `attempt_started`, `followup_asked`,
`followup_answered`, `backend_failed` and `diagnosis_recorded`. Load it with
`pandas.read_json("logs/interactions.jsonl", lines=True)`.

---

## Design decisions and assumptions

1. **PyTutor Mini's code was not available**, so the engine, validator and Groq client were written from the guide. Module names (`app.py`, `tutor.py`, `llm_client.py`, `validator.py`) follow the guide, so V1 parts can be swapped in. If your V1 diagnosis schema or label set differs, change `models.Diagnosis` and `data/categories.json`. The validator will then enforce your schema.
2. **Grading compares whitespace-separated tokens.** `0 1 2` counts as correct for output printed on three lines. The tutor is interested in the learner's mental model of control flow, not their layout. Change `grading.tokens` if layout should matter.
3. **There is a rule-based backend.** It is not in the guide. It gives you an offline development mode, a test baseline that needs no network, and graceful handling of API errors. It is deliberately transparent and simple.
4. **No hints or correctness signals before diagnosis.** The instructions panel describes the program neutrally, and the UI shows no verdict until `stage == "complete"`.
5. **Attempt state lives in memory**, which is fine for a single-process prototype. Replace `AttemptStore` with a database-backed class of the same interface when you need persistence or multiple workers.
6. **The live Groq call has not been tested here** because no API key was available. The client is unit-tested with a stubbed SDK, and the full flow is tested with a scripted fake LLM. Run one real session with your key before relying on it.

## Ideas for extending it

- **Prompt quality:** log a sample of C2 questions and diagnoses and label them by hand. Add rejected patterns to `validator.LEADING_PATTERNS`.
- **Study mode:** assign the condition per learner (for example by a hash of `learner_id`) instead of the header switch, then compare outcomes by condition from the log.
- **Persistence and accounts:** an SQLite `AttemptStore` and a `learners` table, so progress follows the learner across devices.
- **More topics:** add the topic to `Exercise.topic` and `TOPIC_NAMES` in `app.js`, then add misconception categories with probe questions.
- **Multi-turn Socratic dialogue:** generalise `Stage.AWAITING_FOLLOWUP` to a bounded list of turns. The validator already enforces one question per turn.
- **Teacher dashboard:** a read-only view over the JSONL log showing misconception frequency per exercise.

## Background reading (from the project guide)

Johnson et al. (2020) and Evans et al. (2023) on reasoning, symptoms and misconceptions;
Kazemitabaar et al. (2024) on guidance without immediate solutions; Al-Hossami et al.
(2023) on Socratic questioning.
