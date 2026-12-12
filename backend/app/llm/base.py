
from abc import ABC, abstractmethod

from app.schemas.llm import LLMRequest, LLMResponse


class BaseLLMProvider(ABC):

    @abstractmethod
    async def generate(
        self,
        request: LLMRequest
    ) -> LLMResponse:
        """
        Every provider must implement this method.
        """
        pass
