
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


def is_transient_http_status(status_code: int) -> bool:
    """Whether an HTTP response is worth retrying at the same provider."""
    return status_code in {408, 425, 500, 502, 503, 504}


class LLMStructuredOutputError(LLMProviderError):
    """Raised when an LLM response cannot be parsed or validated against a schema."""
    pass
