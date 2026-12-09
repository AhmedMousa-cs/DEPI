import copy
import sys
import types
from types import SimpleNamespace

import pytest

from app.llm.errors import LLMProviderError
from app.llm.providers.groq import GroqProvider, _prepare_strict_schema


def test_strict_schema_is_recursive_and_does_not_mutate_original():
    original = {
        "title": "Output",
        "type": "object",
        "properties": {
            "stories": {
                "type": "array",
                "items": {
                    "type": "object",
                    "title": "Story",
                    "properties": {
                        "ref": {"type": "string", "default": "S1"}
                    },
                },
            }
        },
    }
    snapshot = copy.deepcopy(original)

    result = _prepare_strict_schema(original)

    assert original == snapshot
    assert "title" not in result
    assert result["required"] == ["stories"]
    assert result["additionalProperties"] is False

    story = result["properties"]["stories"]["items"]
    assert story["required"] == ["ref"]
    assert story["additionalProperties"] is False
    assert "title" not in story
    assert "default" not in story["properties"]["ref"]


def install_fake_groq(monkeypatch, create):
    fake_module = types.ModuleType("groq")

    class FakeGroq:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(
                completions=SimpleNamespace(create=create)
            )

    fake_module.Groq = FakeGroq
    monkeypatch.setitem(sys.modules, "groq", fake_module)


def test_gpt_oss_sends_strict_schema_and_returns_usage(monkeypatch):
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content='{"stories": [], "tasks": []}')
                )
            ],
            usage=SimpleNamespace(prompt_tokens=120, completion_tokens=45),
        )

    install_fake_groq(monkeypatch, fake_create)

    provider = GroqProvider(
        model="openai/gpt-oss-120b",
        api_key="test-key",
    )
    messages = [{"role": "user", "content": "Create a plan"}]
    schema = {
        "type": "object",
        "properties": {"stories": {"type": "array"}},
    }

    result = provider.invoke(
        messages=messages,
        response_schema=schema,
        max_tokens=1234,
    )

    assert captured["model"] == "openai/gpt-oss-120b"
    assert captured["max_completion_tokens"] == 1234
    assert captured["reasoning_effort"] == "low"
    assert captured["response_format"]["type"] == "json_schema"
    assert captured["response_format"]["json_schema"]["strict"] is True
    assert captured["messages"] == messages
    assert result.content == '{"stories": [], "tasks": []}'
    assert result.usage.input_tokens == 120
    assert result.usage.output_tokens == 45
    assert result.usage.total_tokens == 165


def test_non_gpt_oss_uses_json_object_and_schema_instruction(monkeypatch):
    captured = {}

    def fake_create(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))],
            usage=None,
        )

    install_fake_groq(monkeypatch, fake_create)

    provider = GroqProvider(model="llama-3.3-70b-versatile", api_key="test-key")
    provider.invoke(
        messages=[{"role": "user", "content": "Make JSON"}],
        response_schema={"type": "object", "properties": {}},
    )

    assert captured["response_format"] == {"type": "json_object"}
    assert "MUST respond strictly in valid JSON" in captured["messages"][-1]["content"]
    assert "reasoning_effort" not in captured


def test_api_error_is_wrapped_as_provider_error(monkeypatch):
    def fake_create(**kwargs):
        raise RuntimeError("simulated provider failure")

    install_fake_groq(monkeypatch, fake_create)

    provider = GroqProvider(model="openai/gpt-oss-120b", api_key="test-key")

    with pytest.raises(LLMProviderError, match="simulated provider failure"):
        provider.invoke(messages=[{"role": "user", "content": "test"}])


def test_json_validate_failure_is_marked_retryable(monkeypatch):
    class BadRequest(Exception):
        status_code = 400

        def __str__(self):
            return ("Error code: 400 - {'error': {'code': 'json_validate_failed', "
                    "'message': 'Failed to generate JSON.'}}")

    def fake_create(**kwargs):
        raise BadRequest()

    install_fake_groq(monkeypatch, fake_create)
    provider = GroqProvider(model="openai/gpt-oss-20b", api_key="test-key")

    with pytest.raises(LLMProviderError) as excinfo:
        provider.invoke(messages=[{"role": "user", "content": "test"}])

    assert excinfo.value.retryable is True
    assert excinfo.value.code == "json_validate_failed"


def test_auth_error_is_not_marked_retryable(monkeypatch):
    class AuthError(Exception):
        status_code = 401

        def __str__(self):
            return "Error code: 401 - invalid api key"

    def fake_create(**kwargs):
        raise AuthError()

    install_fake_groq(monkeypatch, fake_create)
    provider = GroqProvider(model="openai/gpt-oss-20b", api_key="test-key")

    with pytest.raises(LLMProviderError) as excinfo:
        provider.invoke(messages=[{"role": "user", "content": "test"}])

    assert excinfo.value.retryable is False


def test_server_error_is_marked_retryable(monkeypatch):
    class Unavailable(Exception):
        status_code = 503

        def __str__(self):
            return "Error code: 503 - service unavailable"

    def fake_create(**kwargs):
        raise Unavailable()

    install_fake_groq(monkeypatch, fake_create)
    provider = GroqProvider(model="openai/gpt-oss-20b", api_key="test-key")

    with pytest.raises(LLMProviderError) as excinfo:
        provider.invoke(messages=[{"role": "user", "content": "test"}])

    assert excinfo.value.retryable is True
    assert excinfo.value.code == "http_503"






def test_groq_preserves_finish_reason_and_refusal(monkeypatch):
    def fake_create(**kwargs):
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="stop",
                    message=SimpleNamespace(
                        content='{"stories": [], "tasks": []}',
                        refusal="",
                    ),
                )
            ],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5),
        )

    install_fake_groq(monkeypatch, fake_create)
    provider = GroqProvider(model="openai/gpt-oss-120b", api_key="test-key")

    result = provider.invoke(
        messages=[{"role": "user", "content": "test"}],
    )

    assert result.finish_reason == "stop"
    assert result.refusal == ""
