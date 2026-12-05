"""M3: timeout/retry settings must reach the raw SDK clients.

Agents 1-3 call GroqProvider/AnthropicProvider directly (not through the LangChain
model used by Agent 4), so these constructors are the only place the HTTP client's
timeout and retry policy can be configured for those agents.
"""
import sys
import types
from types import SimpleNamespace

import pytest

from app.config import settings
from app.llm.errors import LLMProviderError
from app.llm.providers.anthropic import AnthropicProvider
from app.llm.providers.groq import GroqProvider


def test_groq_provider_passes_timeout_and_retries_to_the_sdk_client(monkeypatch):
    monkeypatch.setattr(settings, "llm_timeout_seconds", 42)
    monkeypatch.setattr(settings, "llm_max_retries", 3)
    captured = {}

    def fake_create(**kwargs):
        raise RuntimeError("no network needed")

    class FakeGroq:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=fake_create))

    fake_module = types.ModuleType("groq")
    fake_module.Groq = FakeGroq
    monkeypatch.setitem(sys.modules, "groq", fake_module)

    provider = GroqProvider(model="x", api_key="test-key")
    with pytest.raises(LLMProviderError):
        provider.invoke(messages=[{"role": "user", "content": "hi"}])

    assert captured.get("timeout") == 42
    assert captured.get("max_retries") == 3


def test_anthropic_provider_passes_timeout_and_retries_to_the_sdk_client(monkeypatch):
    monkeypatch.setattr(settings, "llm_timeout_seconds", 30)
    monkeypatch.setattr(settings, "llm_max_retries", 1)
    captured = {}

    class FakeMessages:
        def create(self, **kwargs):
            raise RuntimeError("no network needed")

    class FakeAnthropic:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.messages = FakeMessages()

    fake_module = types.ModuleType("anthropic")
    fake_module.Anthropic = FakeAnthropic
    monkeypatch.setitem(sys.modules, "anthropic", fake_module)

    provider = AnthropicProvider(model="x", api_key="test-key")
    with pytest.raises(LLMProviderError):
        provider.invoke(messages=[{"role": "user", "content": "hi"}])

    assert captured.get("timeout") == 30
    assert captured.get("max_retries") == 1
