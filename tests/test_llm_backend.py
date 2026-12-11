"""LLM backend behaviour with a scripted fake client (no network)."""

from conftest import FakeLLM, submit

from pytutor.llm_client import LLMError

GOOD_QUESTION = {"question": "Which values do you think i takes as the loop runs?"}
GOOD_DIAGNOSIS = {
    "label": "range_bounds",
    "confidence": "high",
    "evidence": [{"source": "reasoning", "quote": "includes 3", "interpretation": "Stop treated as inclusive."}],
    "feedback": "You expected the loop to reach 3. Look at where range() stops.",
}


def _events(read_log, name):
    return [e for e in read_log() if e["event"] == name]


def test_valid_llm_outputs_are_used(make_client, read_log):
    llm = FakeLLM([GOOD_QUESTION, GOOD_DIAGNOSIS])
    client = make_client(llm=llm)
    first = submit(client).get_json()
    assert first["followup"]["question"] == GOOD_QUESTION["question"]

    final = client.post(f"/api/attempts/{first['attempt_id']}/followup", json={"response": "3 is included"}).get_json()
    assert final["result"]["feedback"] == GOOD_DIAGNOSIS["feedback"]
    recorded = _events(read_log, "diagnosis_recorded")[0]
    assert recorded["source"] == "llm" and recorded["model"] == "fake-model"
    assert client.get("/api/config").get_json()["tutor_mode"] == "groq"


def test_rejected_question_is_retried_with_feedback(make_client):
    llm = FakeLLM([{"question": "Are you sure about that?"}, GOOD_QUESTION])
    client = make_client(llm=llm)
    body = submit(client).get_json()
    assert body["followup"]["question"] == GOOD_QUESTION["question"]
    retry_prompt = llm.calls[1][1]
    assert "previous reply was rejected" in retry_prompt
    assert "leading" in retry_prompt


def test_repeated_invalid_output_falls_back_to_rules(make_client, read_log):
    bad = {"question": "Actually, what is wrong here?"}
    client = make_client(llm=FakeLLM([bad, bad]))
    body = submit(client).get_json()
    assert body["stage"] == "awaiting_followup"
    asked = _events(read_log, "followup_asked")[0]
    assert asked["source"] == "fallback"
    assert _events(read_log, "backend_failed")[0]["backend"] == "llm"


def test_api_error_falls_back_gracefully(make_client, read_log):
    client = make_client(llm=FakeLLM([LLMError("timeout"), LLMError("timeout")]))
    first = submit(client).get_json()
    assert first["stage"] == "awaiting_followup"
    final = client.post(f"/api/attempts/{first['attempt_id']}/followup", json={"response": "x"})
    assert final.status_code == 200
    assert _events(read_log, "diagnosis_recorded")[0]["source"] == "fallback"


def test_fabricated_evidence_is_never_accepted(make_client, read_log):
    fabricated = {**GOOD_DIAGNOSIS, "evidence": [
        {"source": "reasoning", "quote": "words the learner never wrote", "interpretation": "x"}]}
    client = make_client(llm=FakeLLM([fabricated, fabricated]))
    submit(client, condition="C0")
    recorded = _events(read_log, "diagnosis_recorded")[0]
    assert recorded["source"] == "fallback"
    assert all("never wrote" not in ev["quote"] for ev in recorded["evidence"])


def test_c1_never_calls_the_llm_for_its_question(make_client):
    llm = FakeLLM([])
    client = make_client(llm=llm)
    submit(client, condition="C1")
    assert llm.calls == []


def test_prompts_carry_hidden_context_but_responses_do_not(make_client):
    llm = FakeLLM([GOOD_QUESTION])
    client = make_client(llm=llm)
    body = submit(client).get_json()
    system, user = llm.calls[0]
    assert "never reveal" in user.lower()
    assert "0\n1\n2" in user  # the model sees the expected output...
    assert "0\\n1\\n2" not in str(body)  # ...the browser does not
