"""Interaction logging, and the rule that results follow a recorded diagnosis."""

from conftest import submit


def test_full_flow_is_logged_in_order(client, read_log):
    attempt_id = submit(client).get_json()["attempt_id"]
    client.post(f"/api/attempts/{attempt_id}/followup", json={"response": "it includes 3"})
    events = [e["event"] for e in read_log() if e.get("attempt_id") == attempt_id]
    assert events == ["attempt_started", "followup_asked", "followup_answered", "diagnosis_recorded"]


def test_log_holds_hidden_label_and_learner_text(client, read_log):
    submit(client, condition="C0", reasoning="range includes the end")
    entry = next(e for e in read_log() if e["event"] == "diagnosis_recorded")
    assert entry["label"] == "range_bounds"
    assert entry["condition"] == "C0"
    assert entry["source"] == "rules"
    started = next(e for e in read_log() if e["event"] == "attempt_started")
    assert started["reasoning"] == "range includes the end"
    assert started["is_correct"] is False


def test_no_result_is_released_if_the_diagnosis_cannot_be_saved(client, read_log):
    engine = client.application.extensions["pytutor_engine"]
    attempt_id = submit(client).get_json()["attempt_id"]

    real_record = engine.log.record

    def failing_record(event, **fields):
        if event == "diagnosis_recorded":
            raise OSError("disk full")
        real_record(event, **fields)

    engine.log.record = failing_record
    r = client.post(f"/api/attempts/{attempt_id}/followup", json={"response": "a"})
    assert r.status_code == 503
    assert "result" not in r.get_json()

    # Once storage recovers the learner can simply resend.
    engine.log.record = real_record
    r = client.post(f"/api/attempts/{attempt_id}/followup", json={"response": "a"})
    assert r.status_code == 200
    assert "result" in r.get_json()
