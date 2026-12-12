import pytest
from pydantic import BaseModel

from app.llm.exceptions import LLMProviderError, LLMStructuredOutputError
from app.llm.gateway import LLMGateway
from app.llm.retry import RetryManager
from app.llm.structured import extract_json_value
from app.schemas.llm import LLMMessage, LLMRequest, LLMResponse


class ScenarioPlan(BaseModel):
    name: str
    steps: list[str]
    max_bid: int


class ScriptedProvider:
    def __init__(self, responses: list[str | Exception]):
        self.responses = list(responses)
        self.requests: list[LLMRequest] = []

    async def generate(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return LLMResponse(
            provider="groq",
            model="mock-model",
            content=item,
        )


def make_gateway(provider: ScriptedProvider) -> LLMGateway:
    return LLMGateway(
        providers={"groq": provider},
        default_provider="groq",
        retry_manager=RetryManager(max_retries=0, initial_delay=0, max_delay=0, jitter=False),
    )


def test_extract_json_value_handles_fences_and_prose():
    assert extract_json_value('{"a": 1}') == {"a": 1}
    assert extract_json_value('```json\n{"a": 2}\n```') == {"a": 2}
    assert extract_json_value('Here is the JSON:\n{"a": 3}\nDone.') == {"a": 3}

    with pytest.raises(LLMStructuredOutputError):
        extract_json_value("")

    with pytest.raises(LLMStructuredOutputError):
        extract_json_value("no json here")


async def test_generate_structured_success():
    provider = ScriptedProvider(
        ['{"name": "Place Bid", "steps": ["login", "bid"], "max_bid": 500}']
    )
    gateway = make_gateway(provider)

    request = LLMRequest(messages=[LLMMessage(role="user", content="Generate a test scenario")])
    result = await gateway.generate_structured(request, ScenarioPlan)

    assert result.data == ScenarioPlan(name="Place Bid", steps=["login", "bid"], max_bid=500)
    assert result.response.provider == "groq"
    assert provider.requests[0].response_format == "json_object"
    assert provider.requests[0].messages[0].role == "system"
    assert "ScenarioPlan" in provider.requests[0].messages[0].content


async def test_generate_structured_repairs_invalid_output():
    provider = ScriptedProvider(
        [
            '{"name": "Place Bid", "steps": "not-a-list"}',
            '{"name": "Place Bid", "steps": ["login", "bid"], "max_bid": 1000}',
        ]
    )
    gateway = make_gateway(provider)

    request = LLMRequest(messages=[LLMMessage(role="user", content="Generate a test scenario")])
    result = await gateway.generate_structured(request, ScenarioPlan, max_repair_attempts=1)

    assert result.data.max_bid == 1000
    assert len(provider.requests) == 2
    assert "previous response was invalid" in provider.requests[1].messages[-1].content.lower()


async def test_generate_structured_raises_after_exhausting_repairs():
    provider = ScriptedProvider(["not json", "still not json"])
    gateway = make_gateway(provider)

    request = LLMRequest(messages=[LLMMessage(role="user", content="Generate a test scenario")])
    with pytest.raises(LLMStructuredOutputError):
        await gateway.generate_structured(request, ScenarioPlan, max_repair_attempts=1)


async def test_generate_structured_falls_back_when_json_mode_rejected_with_400():
    provider = ScriptedProvider(
        [
            LLMProviderError("json_object unsupported", status_code=400),
            '{"name": "Bid", "steps": ["open"], "max_bid": 250}',
        ]
    )
    gateway = make_gateway(provider)

    request = LLMRequest(messages=[LLMMessage(role="user", content="Generate a test scenario")])
    result = await gateway.generate_structured(request, ScenarioPlan)

    assert result.data.name == "Bid"
    assert provider.requests[0].response_format == "json_object"
    assert provider.requests[1].response_format == "text"
