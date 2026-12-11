"""End-to-end API behaviour for the three diagnostic conditions."""

from conftest import submit

from pytutor.config import DEFAULT_C1_QUESTION


def test_c0_skips_followup_and_completes_immediately(client):
    r = submit(client, condition="C0")
    assert r.status_code == 201
    body = r.get_json()
    assert body["stage"] == "complete"
    assert "followup" not in body
    assert body["result"]["is_correct"] is False
    assert body["result"]["expected_output"] == "0\n1\n2"


def test_c1_asks_the_fixed_question(client):
    body = submit(client, condition="C1").get_json()
    assert body["stage"] == "awaiting_followup"
    assert body["followup"]["question"] == DEFAULT_C1_QUESTION
    assert "result" not in body


def test_c2_asks_a_targeted_question(client):
    body = submit(client, predicted="0 1 2 3", condition="C2").get_json()
    assert body["stage"] == "awaiting_followup"
    # Offline backend targets the misconception the answer matches (range_bounds).
    assert "range" in body["followup"]["question"]
    assert body["followup"]["question"] != DEFAULT_C1_QUESTION


def test_followup_response_completes_the_flow(client):
    attempt_id = submit(client, condition="C2").get_json()["attempt_id"]
    r = client.post(f"/api/attempts/{attempt_id}/followup", json={"response": "0, 1, 2 and 3"})
    assert r.status_code == 200
    result = r.get_json()["result"]
    assert set(result) >= {"is_correct", "expected_output", "explanation", "feedback"}
    assert result["key_idea"]  # a specific misconception was found


def test_correct_answer_with_reasoning_is_diagnosed_as_correct(client):
    r = submit(client, predicted="0\n1\n2", reasoning="range(3) gives 0, 1, 2 and each is printed", condition="C0")
    result = r.get_json()["result"]
    assert result["is_correct"] is True
    assert result["key_idea"] is None


def test_followup_cannot_be_answered_twice(client):
    attempt_id = submit(client).get_json()["attempt_id"]
    client.post(f"/api/attempts/{attempt_id}/followup", json={"response": "first"})
    r = client.post(f"/api/attempts/{attempt_id}/followup", json={"response": "second"})
    assert r.status_code == 409


def test_c0_attempt_rejects_followup(client):
    attempt_id = submit(client, condition="C0").get_json()["attempt_id"]
    r = client.post(f"/api/attempts/{attempt_id}/followup", json={"response": "hello"})
    assert r.status_code == 409


def test_unknown_attempt_and_exercise(client):
    assert client.post("/api/attempts/nope/followup", json={"response": "x"}).status_code == 404
    assert submit(client, exercise_id="nope").status_code == 404
    assert client.get("/api/exercises/nope").status_code == 404


def test_answer_and_reasoning_are_both_required(client):
    r = submit(client, reasoning="   ")
    assert r.status_code == 422
    assert "reasoning" in r.get_json()["error"]
    assert submit(client, predicted="").status_code == 422


def test_unexpected_fields_are_rejected(client):
    r = client.post("/api/attempts", json={"exercise_id": "loops-01", "predicted_output": "1",
                                           "reasoning": "r", "is_correct": True})
    assert r.status_code == 422


def test_condition_switch_can_be_disabled(make_client):
    client = make_client(allow_condition_switch=False)
    body = submit(client, condition="C0").get_json()
    assert body["stage"] == "awaiting_followup"  # default C2 wins


def test_config_reports_offline_mode(client):
    cfg = client.get("/api/config").get_json()
    assert cfg["tutor_mode"] == "offline"
    assert cfg["default_condition"] == "C2"


def test_index_page_renders_three_panels(client):
    html = client.get("/").get_data(as_text=True)
    for heading in ("Instructions", "Python exercise", "Interactive tutor"):
        assert heading in html


# --- Feedback report signals -------------------------------------------------

UNDERSTANDING_TIERS = {"secure", "slip", "developing", "misconception", "unclear"}


def test_correct_output_reports_understanding_separately(client):
    r = submit(client, predicted="0\n1\n2", reasoning="range(3) gives 0, 1, 2 and each is printed", condition="C0")
    result = r.get_json()["result"]
    assert result["is_correct"] is True
    assert result["understanding"] in UNDERSTANDING_TIERS
    assert result["focus_area"] is None


def test_tentative_reasoning_is_not_reported_as_secure(client):
    r = submit(client, predicted="0\n1\n2", reasoning="not sure, maybe it stops before 3", condition="C0")
    result = r.get_json()["result"]
    assert result["is_correct"] is True
    assert result["understanding"] == "developing"


def test_known_misconception_names_a_focus_area(client):
    attempt_id = submit(client).get_json()["attempt_id"]
    result = client.post(f"/api/attempts/{attempt_id}/followup", json={"response": "It stops at 3"}).get_json()["result"]
    assert result["is_correct"] is False
    assert result["understanding"] == "misconception"
    assert result["focus_area"]


# --- Exercise limit ----------------------------------------------------------


def test_exercise_limit_hides_later_exercises(make_client):
    client = make_client(exercise_limit=3)
    listing = client.get("/api/exercises").get_json()["exercises"]
    assert [e["id"] for e in listing] == ["loops-01", "loops-02", "loops-03"]
    assert client.get("/api/exercises/loops-04").status_code == 404


def test_no_exercise_limit_serves_everything(make_client):
    client = make_client(exercise_limit=None)
    assert len(client.get("/api/exercises").get_json()["exercises"]) == 12


def test_exercise_limit_env_parsing(monkeypatch):
    from pytutor.config import Settings

    monkeypatch.delenv("PYTUTOR_EXERCISE_LIMIT", raising=False)
    assert Settings.from_env().exercise_limit == 3
    monkeypatch.setenv("PYTUTOR_EXERCISE_LIMIT", "")
    assert Settings.from_env().exercise_limit is None
    monkeypatch.setenv("PYTUTOR_EXERCISE_LIMIT", "5")
    assert Settings.from_env().exercise_limit == 5
