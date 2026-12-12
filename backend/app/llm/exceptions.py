
class LLMProviderError(Exception):
    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        retry_after: str | None = None,
    ):
        self.message = message
        self.status_code = status_code
        self.retry_after = retry_after
        super().__init__(message)


class LLMRateLimitError(LLMProviderError):
    pass


class LLMAuthenticationError(LLMProviderError):
    pass


class LLMConfigurationError(LLMProviderError):
    pass


class LLMTemporaryError(LLMProviderError):
    """Temporary provider failure; another provider may be tried."""
    pass


class LLMStructuredOutputError(LLMProviderError):
    """Raised when an LLM response cannot be parsed or validated against a schema."""
    pass
