"""GroqLLMClient parsing and error handling, with the SDK call stubbed out."""

from types import SimpleNamespace

import pytest

from pytutor.llm_client import GroqLLMClient, LLMError


def _client_returning(content=None, error=None):
    client = GroqLLMClient(api_key="test-key", model="openai/gpt-oss-120b", temperature=0.2)
    captured = {}

    def create(**kwargs):
        captured.update(kwargs)
        if error:
            raise error
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    client._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return client, captured


def test_parses_json_and_sends_retained_configuration():
    client, sent = _client_returning('{"question": "What is i?"}')
    assert client.complete_json("sys", "user") == {"question": "What is i?"}
    assert sent["model"] == "openai/gpt-oss-120b"
    assert sent["temperature"] == 0.2
    assert sent["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize("content", ["not json", "[1, 2]", ""])
def test_unusable_content_raises(content):
    client, _ = _client_returning(content)
    with pytest.raises(LLMError):
        client.complete_json("s", "u")


def test_transport_errors_are_wrapped():
    client, _ = _client_returning(error=TimeoutError("slow"))
    with pytest.raises(LLMError, match="TimeoutError"):
        client.complete_json("s", "u")


def test_missing_key_is_rejected():
    with pytest.raises(LLMError):
        GroqLLMClient(api_key="")
