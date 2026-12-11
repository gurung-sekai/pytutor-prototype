"""Hidden-label isolation: nothing diagnostic reaches the browser early."""

import json

from conftest import HIDDEN_FIELDS, submit

from pytutor.config import Settings
from pytutor.exercises import ExerciseBank

BANK = ExerciseBank.from_files(Settings().exercises_path, Settings().categories_path)
LABEL_IDS = BANK.all_label_ids


def _assert_no_labels(payload: dict):
    text = json.dumps(payload)
    leaked = [label for label in LABEL_IDS if label in text]
    assert not leaked, f"hidden labels leaked: {leaked}"


def test_exercise_endpoints_expose_only_public_fields(client):
    listing = client.get("/api/exercises").get_json()["exercises"]
    for summary in listing:
        detail = client.get(f"/api/exercises/{summary['id']}").get_json()["exercise"]
        for field in HIDDEN_FIELDS:
            assert field not in summary and field not in detail
        exercise = BANK.get(summary["id"])
        assert exercise.explanation not in json.dumps(detail)


def test_followup_stage_reveals_no_correctness_answer_or_label(client):
    for condition in ("C1", "C2"):
        body = submit(client, condition=condition).get_json()
        assert set(body) == {"attempt_id", "stage", "followup"}
        assert set(body["followup"]) == {"question"}
        _assert_no_labels(body)


def test_final_result_hides_label_by_default(client):
    attempt_id = submit(client).get_json()["attempt_id"]
    body = client.post(f"/api/attempts/{attempt_id}/followup", json={"response": "x y z"}).get_json()
    assert "diagnosis" not in body["result"]
    _assert_no_labels(body)


def test_developer_flag_exposes_label_only_in_final_result(make_client):
    client = make_client(show_diagnosis_labels=True)
    first = submit(client).get_json()
    _assert_no_labels(first)
    final = client.post(f"/api/attempts/{first['attempt_id']}/followup", json={"response": "x"}).get_json()
    assert final["result"]["diagnosis"]["label"] == "range_bounds"


def test_api_key_never_reaches_the_browser(make_client):
    from conftest import FakeLLM

    secret = "gsk_test_secret_value"
    llm = FakeLLM([{"question": "Which values does i take during the loop?"}])
    client = make_client(llm=llm, groq_api_key=secret, llm_mode="groq")
    pages = [client.get("/"), client.get("/api/config"), client.get("/api/exercises"), submit(client)]
    for response in pages:
        assert secret not in response.get_data(as_text=True)
