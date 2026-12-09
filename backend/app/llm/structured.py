import json
import logging
from typing import Type, TypeVar

from pydantic import BaseModel, ValidationError

from app.config import settings
from app.llm.contracts import ChatModel, LLMUsage, StructuredResult
from app.llm.errors import (
    LLMConfigurationError,
    LLMProviderError,
    StructuredValidationError,
)

log = logging.getLogger("nexus.llm")
T = TypeVar("T", bound=BaseModel)


def _retry_json_hint() -> str:
    """Appended after a provider rejects invalid JSON, to steer the next attempt."""
    return (
        "Your previous response was rejected because it was not valid JSON. Reply with "
        "ONE raw JSON object that matches the schema exactly — no markdown, no headings, "
        "no commentary. Every field must be its own JSON property: never paste labels "
        "such as 'Recommended:', 'Assumptions:' or 'Evidence:' inside the `detail` or "
        "`reply` string values. Keep each `detail` to one or two sentences."
    )


def structured_call(
    *,
    model: ChatModel,
    messages: list[dict[str, str]],
    schema: Type[T],
    max_attempts: int = 3,
    max_tokens: int | None = None,
) -> StructuredResult:
    max_tokens = max_tokens or settings.llm_max_output_tokens
    curr_messages = list(messages)
    json_schema = schema.model_json_schema()

    total_in = 0
    total_out = 0
    total_cost = 0.0
    last_raw = ""
    last_model = ""
    last_finish_reason = None
    last_refusal = None

    for attempt in range(1, max_attempts + 1):
        try:
            res = model.invoke(
                messages=curr_messages,
                response_schema=json_schema,
                max_tokens=max_tokens,
            )
        except LLMConfigurationError:
            raise
        except LLMProviderError as exc:
            if getattr(exc, "retryable", False) and attempt < max_attempts:
                log.warning(
                    "Retryable provider error on attempt %d/%d for %s: %s",
                    attempt, max_attempts, schema.__name__, exc,
                )
                curr_messages.append({"role": "user", "content": _retry_json_hint()})
                continue
            raise
        except Exception as exc:
            log.error("Provider invocation error on attempt %d: %s", attempt, exc)
            raise LLMProviderError(
                f"Provider invocation failed: {exc}"
            ) from exc

        last_raw = res.content or ""
        last_model = res.model
        last_finish_reason = getattr(res, "finish_reason", None)
        last_refusal = getattr(res, "refusal", None)

        total_in += res.usage.input_tokens
        total_out += res.usage.output_tokens
        total_cost += res.usage.estimated_cost_usd

        try:
            clean_content = last_raw.strip()

            if clean_content.startswith("```json"):
                clean_content = clean_content[7:]
            elif clean_content.startswith("```"):
                clean_content = clean_content[3:]

            if clean_content.endswith("```"):
                clean_content = clean_content[:-3]

            data = json.loads(clean_content.strip())
            parsed_val = schema.model_validate(data)

            return StructuredResult(
                value=parsed_val,
                raw_text=last_raw,
                usage=LLMUsage(
                    input_tokens=total_in,
                    output_tokens=total_out,
                    total_tokens=total_in + total_out,
                    estimated_cost_usd=round(total_cost, 6),
                ),
                model=last_model,
                attempts=attempt,
                finish_reason=last_finish_reason,
                refusal=last_refusal,
            )

        except (json.JSONDecodeError, ValidationError) as val_err:
            log.warning(
                "Structured validation error on attempt %d/%d for %s. "
                "finish_reason=%s refusal_present=%s error=%s",
                attempt,
                max_attempts,
                schema.__name__,
                last_finish_reason,
                bool(last_refusal),
                val_err,
            )

            if attempt == max_attempts:
                diagnostic = (
                    f"finish_reason={last_finish_reason!r}; "
                    f"refusal={last_refusal!r}; "
                    f"validation_error={val_err}"
                )
                error = StructuredValidationError(
                    f"Failed to generate valid {schema.__name__} "
                    f"after {max_attempts} attempts. {diagnostic}"
                )
                error.finish_reason = last_finish_reason
                error.refusal = last_refusal
                error.raw_text = last_raw
                error.usage = LLMUsage(
                    input_tokens=total_in,
                    output_tokens=total_out,
                    total_tokens=total_in + total_out,
                    estimated_cost_usd=round(total_cost, 6),
                )
                raise error from val_err

            curr_messages.append(
                {"role": "assistant", "content": last_raw}
            )
            curr_messages.append(
                {
                    "role": "user",
                    "content": (
                        f"Your previous output failed validation with error:\n"
                        f"{val_err}\n"
                        f"Provider finish_reason: {last_finish_reason}\n"
                        "Please fix the error and respond strictly conforming "
                        f"to the {schema.__name__} schema."
                    ),
                }
            )

    raise StructuredValidationError(
        f"Failed to parse {schema.__name__} response."
    )
