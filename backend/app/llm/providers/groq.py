
import copy
import json
import os
import re

from app.config import settings
from app.llm.contracts import LLMUsage, ModelResponse
from app.llm.errors import LLMConfigurationError, LLMProviderError


_RETRYABLE_HTTP = {408, 409, 425, 429, 500, 502, 503, 504}
_CODE_RE = re.compile(r"['\"]code['\"]\s*:\s*['\"]([A-Za-z0-9_]+)['\"]")


def _classify_provider_error(exc: Exception) -> tuple[str | None, bool]:
    """Return (provider code, retryable) for a failed Groq call.

    Groq rejects a model that emits syntactically invalid JSON with a 400 whose
    body carries ``json_validate_failed``. That is a generation hiccup, not a bad
    request, so it is worth re-prompting. Auth/validation errors are not.
    """
    text = f"{exc} {getattr(exc, 'body', '') or ''}"
    match = _CODE_RE.search(text)
    code = match.group(1) if match else None
    if "json_validate_failed" in text or "Failed to generate JSON" in text:
        return "json_validate_failed", True
    status = getattr(exc, "status_code", None)
    if isinstance(status, int) and status in _RETRYABLE_HTTP:
        return code or f"http_{status}", True
    if type(exc).__name__ in {
        "APIConnectionError", "APITimeoutError", "RateLimitError", "InternalServerError",
    }:
        return code or type(exc).__name__, True
    return code, False


def _prepare_strict_schema(response_schema: dict) -> dict:
    """Convert a Pydantic JSON schema to Groq strict structured-output format."""
    schema = copy.deepcopy(response_schema)

    def prepare(node):
        if isinstance(node, dict):
            # Remove schema metadata, not property names.
            node.pop("default", None)
            node.pop("title", None)

            if node.get("type") == "object" and "properties" in node:
                properties = node["properties"]
                node["required"] = list(properties.keys())
                node["additionalProperties"] = False

                for property_schema in properties.values():
                    prepare(property_schema)

            for key, value in list(node.items()):
                if key != "properties":
                    prepare(value)

        elif isinstance(node, list):
            for value in node:
                prepare(value)

    prepare(schema)
    return schema


class GroqProvider:
    def __init__(self, model: str | None = None, api_key: str | None = None):
        self.model = model or getattr(settings, "model_llm", os.getenv("MODEL_LLM", ""))
        self.api_key = api_key or getattr(settings, "groq_api_key", os.getenv("GROQ_API_KEY", ""))
        if not self.api_key or self.api_key == "dummy-key-for-tests":
            raise LLMConfigurationError("Missing or invalid GROQ_API_KEY")
        self.timeout = float(getattr(settings, "llm_timeout_seconds", 60) or 60)
        self.max_retries = max(0, int(getattr(settings, "llm_max_retries", 2)))

    def invoke(
        self,
        *,
        messages: list[dict[str, str]],
        response_schema: dict | None = None,
        max_tokens: int = 2000,
    ) -> ModelResponse:
        try:
            from groq import Groq
        except ImportError as e:
            raise LLMConfigurationError("groq package is not installed.") from e

        client = Groq(
            api_key=self.api_key,
            timeout=self.timeout,
            max_retries=self.max_retries,
        )
        formatted = list(messages)

        is_gpt_oss = "gpt-oss" in self.model.lower()

        if response_schema and formatted and not is_gpt_oss:
            # Keep legacy behavior for models not using strict structured outputs.
            instruction = (
                "\n\nYou MUST respond strictly in valid JSON conforming to this schema:\n"
                f"{json.dumps(response_schema, indent=2)}\n"
                "Do not include markdown code block syntax or extra text."
            )
            formatted[-1] = {
                "role": formatted[-1]["role"],
                "content": formatted[-1]["content"] + instruction,
            }

        kwargs: dict = {
            "model": self.model,
            "messages": formatted,
            "max_completion_tokens": max_tokens,
            "temperature": 0.0,
        }

        if response_schema:
            if is_gpt_oss:
                strict_schema = _prepare_strict_schema(response_schema)
                kwargs["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "structured_response",
                        "strict": True,
                        "schema": strict_schema,
                    },
                }
            else:
                kwargs["response_format"] = {"type": "json_object"}

        if is_gpt_oss:
            kwargs["reasoning_effort"] = "low"

        try:
            response = client.chat.completions.create(**kwargs)
            choice = response.choices[0]
            message = choice.message
            content = message.content or ""
            refusal = getattr(message, "refusal", None)
            finish_reason = getattr(choice, "finish_reason", None)
            tin = response.usage.prompt_tokens if response.usage else 0
            tout = response.usage.completion_tokens if response.usage else 0

            return ModelResponse(
                content=content,
                usage=LLMUsage(
                    input_tokens=tin,
                    output_tokens=tout,
                    total_tokens=tin + tout,
                    estimated_cost_usd=0.0,
                ),
                model=self.model,
                finish_reason=finish_reason,
                refusal=refusal,
            )
        except Exception as exc:
            code, retryable = _classify_provider_error(exc)
            raise LLMProviderError(
                f"Groq API error: {exc}", retryable=retryable, code=code
            ) from exc
