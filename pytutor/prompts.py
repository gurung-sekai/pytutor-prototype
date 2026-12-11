"""Prompt templates for the two LLM tasks: C2 follow-up questions and diagnoses.

Kept separate from the engine so prompts can be iterated on (and diffed in
version control) without touching control flow. Both prompts ask for a single
JSON object that maps directly onto a Pydantic model in ``models.py``.
"""

from __future__ import annotations

import json

from pytutor.attempts import Attempt
from pytutor.models import Category, Exercise

FOLLOWUP_SYSTEM = """\
You are a Socratic Python tutor helping a novice who has just predicted the output of a short program and explained their reasoning.

Your task: ask exactly ONE follow-up question that will reveal how the learner is thinking about the program, so that their understanding can be diagnosed afterwards.

Rules for the question:
- It must be targeted: refer to the specific line, value or construct most likely to expose the learner's reasoning, given what they wrote.
- It must be non-leading: do not suggest what the right reasoning is, and do not hint at the answer.
- Do not say or imply whether the learner is right or wrong. Avoid words such as "correct", "wrong", "actually", "are you sure", "remember", "hint".
- Never state the program's real output or any value it produces that the learner has not already mentioned.
- Never mention diagnostic category names or ids.
- One sentence, ending with a single question mark, under 40 words, in plain British English.

Reply with a JSON object only: {"question": "<your question>"}"""


DIAGNOSIS_SYSTEM = """\
You are a careful diagnostician for a Python tutoring system. A novice predicted the output of a short program, explained their reasoning and may have answered one follow-up question. Distinguish symptoms (the wrong output) from the underlying misconception, and base every claim on the learner's own words.

Choose exactly one label from the list provided. Rules:
- If the prediction is correct, use "correct_understanding", "fragile_understanding" or "uncertain".
- If the prediction is incorrect, never use "correct_understanding" or "fragile_understanding".
- Use "uncertain" when the learner's words do not support any label with reasonable confidence.
- Every evidence quote must be copied verbatim from the named source ("answer", "reasoning" or "followup_response"). Give one to three evidence items; none only if the label is "uncertain".
- "feedback" is shown to the learner after the diagnosis. Write two or three supportive sentences in British English that address their specific reasoning. Never mention label names or ids.

Reply with a JSON object only:
{"label": "<label id>", "confidence": "low" | "medium" | "high",
 "evidence": [{"source": "answer" | "reasoning" | "followup_response", "quote": "<verbatim>", "interpretation": "<what it shows>"}],
 "feedback": "<learner-facing feedback>"}"""


def _labels_block(options: list[Category]) -> str:
    return "\n".join(f"- {c.id}: {c.description}" for c in options)


def _learner_block(attempt: Attempt) -> str:
    return json.dumps(
        {
            "predicted_output": attempt.predicted_output,
            "reasoning": attempt.reasoning,
        },
        ensure_ascii=False,
        indent=2,
    )


def followup_user_prompt(exercise: Exercise, attempt: Attempt, options: list[Category]) -> str:
    return f"""\
Program:
```python
{exercise.code.rstrip()}
```

Actual output (for your reference only; never reveal it):
```
{exercise.expected_output}
```

The learner's prediction was {"correct" if attempt.is_correct else "incorrect"} (do not reveal this).

Misconceptions this exercise is designed to surface (for targeting only; never name them):
{_labels_block(options)}

Learner submission:
{_learner_block(attempt)}"""


def diagnosis_user_prompt(exercise: Exercise, attempt: Attempt, options: list[Category]) -> str:
    followup = "No follow-up question was asked."
    if attempt.followup_question:
        followup = json.dumps(
            {"question": attempt.followup_question, "followup_response": attempt.followup_response},
            ensure_ascii=False,
            indent=2,
        )
    return f"""\
Program:
```python
{exercise.code.rstrip()}
```

Actual output:
```
{exercise.expected_output}
```

Reference explanation: {exercise.explanation}

The learner's prediction is {"CORRECT" if attempt.is_correct else "INCORRECT"}.

Allowed labels:
{_labels_block(options)}

Learner submission:
{_learner_block(attempt)}

Follow-up exchange:
{followup}"""


def retry_suffix(errors: list[str]) -> str:
    """Appended to the user prompt when the previous reply failed validation."""
    bullet_list = "\n".join(f"- {e}" for e in errors)
    return f"\n\nYour previous reply was rejected for these reasons:\n{bullet_list}\nFix every issue and reply again with JSON only."
