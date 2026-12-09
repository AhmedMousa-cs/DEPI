class LLMError(Exception):
    """Base exception for all LLM module errors."""


class LLMConfigurationError(LLMError):
    """Raised when LLM configuration or provider setup is missing/invalid."""


class LLMProviderError(LLMError):
    """Raised when the downstream LLM provider API call fails.

    ``retryable`` marks failures worth re-prompting for — a provider that rejected
    syntactically invalid JSON (Groq ``json_validate_failed``) or a transient
    upstream fault — as opposed to auth/configuration errors that will never fix
    themselves. ``code`` is the provider's error code when it exposes one.
    """

    def __init__(self, message: str = "", *, retryable: bool = False, code: str | None = None):
        super().__init__(message)
        self.retryable = retryable
        self.code = code


class StructuredValidationError(LLMError):
    """Raised when structured output fails schema validation after max retries."""


class LLMBudgetExceeded(LLMError):
    """Raised when job or daily budget limits are exceeded."""
