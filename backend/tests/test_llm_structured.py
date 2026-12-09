import pytest
from pydantic import BaseModel, ConfigDict, Field

from app.llm.contracts import LLMUsage, ModelResponse
from app.llm.errors import LLMConfigurationError, LLMProviderError, StructuredValidationError
from app.llm.structured import structured_call


class DemoExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)


class FakeModel:
    def __init__(self, responses: list[str] | None = None, raise_auth_error: bool = False):
        self.responses = list(responses or [])
        self.raise_auth_error = raise_auth_error
        self.calls = []

    def invoke(
        self,
        *,
        messages: list[dict[str, str]],
        response_schema: dict | None = None,
        max_tokens: int = 2000,
    ) -> ModelResponse:
        self.calls.append({"messages": list(messages), "schema": response_schema})

        if self.raise_auth_error:
            raise LLMConfigurationError("Invalid API Key")

        resp_text = self.responses.pop(0) if self.responses else "{}"
        return ModelResponse(
            content=resp_text,
            usage=LLMUsage(
                input_tokens=100,
                output_tokens=50,
                total_tokens=150,
                estimated_cost_usd=0.001,
            ),
            model="fake-llama-3.3",
        )


def test_fake_model_does_not_require_network():
    model = FakeModel(responses=['{"title": "Demo", "confidence": 0.95}'])
    res = model.invoke(messages=[{"role": "user", "content": "hello"}])
    assert res.content == '{"title": "Demo", "confidence": 0.95}'
    assert res.usage.total_tokens == 150


def test_valid_structured_response():
    fake_json = '{"title": "System Architecture", "confidence": 0.98}'
    model = FakeModel(responses=[fake_json])

    res = structured_call(
        model=model,
        messages=[{"role": "user", "content": "extract info"}],
        schema=DemoExtraction,
    )

    assert isinstance(res.value, DemoExtraction)
    assert res.value.title == "System Architecture"
    assert res.value.confidence == 0.98
    assert res.attempts == 1
    assert res.usage.total_tokens == 150
    assert res.usage.estimated_cost_usd == 0.001


def test_invalid_response_retries_and_succeeds():
    invalid_json = '{"title": "", "confidence": 1.5}'
    valid_json = '{"title": "Valid Spec", "confidence": 0.8}'
    model = FakeModel(responses=[invalid_json, valid_json])

    res = structured_call(
        model=model,
        messages=[{"role": "user", "content": "extract info"}],
        schema=DemoExtraction,
        max_attempts=3,
    )

    assert res.value.title == "Valid Spec"
    assert res.attempts == 2
    assert res.usage.total_tokens == 300
    assert len(model.calls) == 2


def test_validation_error_is_sent_to_next_attempt():
    invalid_json = '{"title": "Spec"}'
    valid_json = '{"title": "Spec", "confidence": 0.5}'
    model = FakeModel(responses=[invalid_json, valid_json])

    structured_call(
        model=model,
        messages=[{"role": "user", "content": "extract"}],
        schema=DemoExtraction,
        max_attempts=2,
    )

    second_call_messages = model.calls[1]["messages"]
    assert len(second_call_messages) == 3
    assert second_call_messages[1]["role"] == "assistant"
    assert "validation with error" in second_call_messages[2]["content"]


def test_max_attempts_raise_structured_validation_error():
    invalid_json = '{"title": "Spec", "confidence": 99}'
    model = FakeModel(responses=[invalid_json, invalid_json, invalid_json])

    with pytest.raises(StructuredValidationError) as excinfo:
        structured_call(
            model=model,
            messages=[{"role": "user", "content": "extract"}],
            schema=DemoExtraction,
            max_attempts=3,
        )

    assert "after 3 attempts" in str(excinfo.value)


def test_provider_auth_error_is_not_retried_forever():
    model = FakeModel(raise_auth_error=True)

    with pytest.raises(LLMConfigurationError):
        structured_call(
            model=model,
            messages=[{"role": "user", "content": "test"}],
            schema=DemoExtraction,
            max_attempts=3,
        )

    assert len(model.calls) == 1


class FlakyProviderModel:
    """Raises queued provider errors, then returns queued JSON responses."""

    def __init__(self, errors, responses):
        self.errors = list(errors)
        self.responses = list(responses)
        self.calls = []

    def invoke(self, *, messages, response_schema=None, max_tokens=2000):
        self.calls.append(list(messages))
        if self.errors:
            raise self.errors.pop(0)
        return ModelResponse(
            content=self.responses.pop(0),
            usage=LLMUsage(input_tokens=10, output_tokens=5, total_tokens=15,
                           estimated_cost_usd=0.0),
            model="flaky-fake",
        )


def test_retryable_provider_error_is_retried_with_a_hint():
    model = FlakyProviderModel(
        [LLMProviderError("Groq API error: json_validate_failed",
                          retryable=True, code="json_validate_failed")],
        ['{"title": "Recovered", "confidence": 0.7}'],
    )

    res = structured_call(
        model=model,
        messages=[{"role": "user", "content": "extract"}],
        schema=DemoExtraction,
        max_attempts=3,
    )

    assert res.value.title == "Recovered"
    assert res.attempts == 2
    assert len(model.calls) == 2
    # The retry carries a corrective user turn that names the JSON failure.
    assert model.calls[1][-1]["role"] == "user"
    assert "not valid JSON" in model.calls[1][-1]["content"]


def test_non_retryable_provider_error_is_raised_without_retry():
    model = FlakyProviderModel(
        [LLMProviderError("Groq API error: invalid api key",
                          retryable=False, code="invalid_api_key")],
        [],
    )

    with pytest.raises(LLMProviderError):
        structured_call(
            model=model,
            messages=[{"role": "user", "content": "extract"}],
            schema=DemoExtraction,
            max_attempts=3,
        )

    assert len(model.calls) == 1


def test_retryable_provider_error_gives_up_after_max_attempts():
    model = FlakyProviderModel(
        [LLMProviderError("json_validate_failed", retryable=True, code="json_validate_failed")
         for _ in range(3)],
        [],
    )

    with pytest.raises(LLMProviderError):
        structured_call(
            model=model,
            messages=[{"role": "user", "content": "extract"}],
            schema=DemoExtraction,
            max_attempts=3,
        )

    assert len(model.calls) == 3


def test_schema_rejects_extra_fields():
    extra_field_json = '{"title": "Demo", "confidence": 0.9, "extra": "forbidden"}'
    valid_json = '{"title": "Demo", "confidence": 0.9}'
    model = FakeModel(responses=[extra_field_json, valid_json])

    res = structured_call(
        model=model,
        messages=[{"role": "user", "content": "test"}],
        schema=DemoExtraction,
        max_attempts=2,
    )

    assert res.attempts == 2



class MetadataFakeModel:
    def __init__(self, responses):
        self.responses = list(responses)

    def invoke(self, *, messages, response_schema=None, max_tokens=2000):
        content, finish_reason, refusal = self.responses.pop(0)
        return ModelResponse(
            content=content,
            usage=LLMUsage(
                input_tokens=10,
                output_tokens=5,
                total_tokens=15,
                estimated_cost_usd=0.0,
            ),
            model="metadata-fake",
            finish_reason=finish_reason,
            refusal=refusal,
        )


def test_structured_call_preserves_finish_reason_and_refusal():
    model = MetadataFakeModel([
        ('{"title": "Valid", "confidence": 0.9}', "stop", None)
    ])

    result = structured_call(
        model=model,
        messages=[{"role": "user", "content": "extract"}],
        schema=DemoExtraction,
    )

    assert result.finish_reason == "stop"
    assert result.refusal is None


def test_structured_validation_error_preserves_last_response_metadata():
    invalid = '{"title": "Spec", "confidence": 99}'
    model = MetadataFakeModel([
        (invalid, "length", None),
        (invalid, "stop", "policy refusal"),
    ])

    with pytest.raises(StructuredValidationError) as excinfo:
        structured_call(
            model=model,
            messages=[{"role": "user", "content": "extract"}],
            schema=DemoExtraction,
            max_attempts=2,
        )

    assert excinfo.value.finish_reason == "stop"
    assert excinfo.value.refusal == "policy refusal"
    assert excinfo.value.raw_text == invalid
    assert excinfo.value.usage.total_tokens == 30
