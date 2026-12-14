from types import SimpleNamespace

import pytest

from app.agents.schemas.application import (
    ApplicationMap,
    AuthenticationInfo,
    PageInfo,
)
from app.agents.schemas.personas import Persona, PersonaType
from app.agents.schemas.scenarios import (
    CredentialField,
    Scenario,
    ScenarioAction,
    ScenarioType,
    ScenarioStep,
)
from app.agents.schemas.target import Target
from app.execution.browser_worker import BrowserExecutionWorker
from app.execution.credentials import ResolvedCredential


class FakeLocator:
    def __init__(self, page, selector):
        self.page = page
        self.selector = selector
        self.first = self

    async def count(self):
        return 1

    async def is_visible(self):
        if self.selector == 'input[type="password"]':
            return self.page.password_visible
        return True

    async def fill(self, value):
        self.page.events.append(("fill", self.selector, value))

    async def click(self):
        self.page.events.append(("click", self.selector))
        self.page.password_visible = False

    async def select_option(self, value):
        self.page.events.append(("select", self.selector, value))

    async def inner_text(self):
        return "Auction room"


class FakePage:
    def __init__(self):
        self.url = "about:blank"
        self.events = []
        self.password_visible = True

    async def goto(self, url, **kwargs):
        self.url = url
        self.events.append(("goto", url))
        return SimpleNamespace(status=200)

    def locator(self, selector):
        return FakeLocator(self, selector)

    async def close(self):
        return None


class FakeContext:
    def __init__(self, context_id, headers):
        self.context_id = context_id
        self.headers = headers
        self.pages = []

    async def route(self, *args):
        return None

    async def new_page(self):
        page = FakePage()
        self.pages.append(page)
        return page

    async def cookies(self):
        return [{"name": "session", "value": self.context_id}]

    async def close(self):
        return None


class FakeBrowser:
    def __init__(self):
        self.contexts = []

    async def new_context(self, **kwargs):
        context = FakeContext(str(len(self.contexts) + 1), kwargs.get("extra_http_headers"))
        self.contexts.append(context)
        return context


class FakeBrowserManager:
    def __init__(self):
        self.browser = FakeBrowser()
        self.context = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None


def login_scenario(persona_name: str, role: str) -> Scenario:
    return Scenario(
        name=f"Login {role}",
        description="Authenticate the test account.",
        scenario_type=ScenarioType.FUNCTIONAL,
        required_persona=persona_name,
        target_pages=["https://example.com/login"],
        expected_outcome="The account reaches the auction room.",
        steps=[
            ScenarioStep(
                action="Fill username",
                description="Enter the assigned account username.",
                expected_result="Username entered.",
                operation=ScenarioAction.FILL,
                selector="#username",
                credential_field=CredentialField.USERNAME,
            ),
            ScenarioStep(
                action="Fill password",
                description="Enter the assigned account password.",
                expected_result="Password entered.",
                operation=ScenarioAction.FILL,
                selector="#password",
                credential_field=CredentialField.PASSWORD,
            ),
            ScenarioStep(
                action="Submit login",
                description="Submit the observed login form.",
                expected_result="Login form submitted.",
                operation=ScenarioAction.CLICK,
                selector='button[type="submit"]',
            ),
        ],
    )


@pytest.mark.asyncio
async def test_personas_login_with_separate_browser_sessions():
    target = Target(
        name="Example",
        target_url="https://example.com",
        objective="Test a separate login session for each account.",
        credential_refs={"bidder_a": "A", "bidder_b": "B"},
    )
    app_map = ApplicationMap(
        application_name="Example",
        base_url="https://example.com",
        authentication=AuthenticationInfo(
            authentication_type="form",
            login_url="https://example.com/login",
        ),
    )
    personas = [
        Persona(
            name="Bidder A",
            persona_type=PersonaType.AUTHENTICATED_USER,
            description="First test account.",
            behavior_description="Place bids steadily.",
            authentication_required=True,
            credential_role="bidder_a",
            scenarios=["Login A"],
        ),
        Persona(
            name="Bidder B",
            persona_type=PersonaType.AUTHENTICATED_USER,
            description="Second test account.",
            behavior_description="Place bids steadily.",
            authentication_required=True,
            credential_role="bidder_b",
            scenarios=["Login B"],
        ),
    ]
    credentials = {
        "bidder_a": ResolvedCredential("bidder_a", username="a", password="secret-a"),
        "bidder_b": ResolvedCredential("bidder_b", username="b", password="secret-b"),
    }
    manager = FakeBrowserManager()
    worker = BrowserExecutionWorker(browser_manager_factory=lambda: manager)

    records, cookies = await worker.execute(
        target=target,
        scenarios=[login_scenario("Bidder A", "A"), login_scenario("Bidder B", "B")],
        application_map=app_map,
        personas=personas,
        credentials=credentials,
    )

    assert len(manager.browser.contexts) == 2
    assert cookies == {"Bidder A": {"session": "1"}, "Bidder B": {"session": "2"}}
    assert all(record.success for record in records)
    assert {record.persona_name for record in records} == {"Bidder A", "Bidder B"}
    assert [event for page in manager.browser.contexts[0].pages for event in page.events if event[0] == "fill"] == [
        ("fill", "#username", "a"),
        ("fill", "#password", "secret-a"),
    ]
    assert [event for page in manager.browser.contexts[1].pages for event in page.events if event[0] == "fill"] == [
        ("fill", "#username", "b"),
        ("fill", "#password", "secret-b"),
    ]


@pytest.mark.asyncio
async def test_browser_worker_uses_observed_login_form_and_confirms_submission():
    target = Target(
        name="Example",
        target_url="https://example.com",
        objective="Sign in and open the auction room.",
        credential_refs={"bidder_a": "A"},
    )
    app_map = ApplicationMap(
        application_name="Example",
        base_url="https://example.com",
        pages=[
            PageInfo(
                name="Login",
                url="https://example.com/login",
                elements=[
                    "Form field: type=email, name=email, selector=#email",
                    "Form field: type=password, name=password, selector=#passcode",
                    'Button: Sign in, selector=button[data-testid="sign-in"]',
                ],
            )
        ],
        authentication=AuthenticationInfo(
            authentication_type="form",
            login_url="https://example.com/login",
        ),
    )
    persona = Persona(
        name="Bidder A",
        persona_type=PersonaType.AUTHENTICATED_USER,
        description="Auction bidder.",
        behavior_description="Places bids steadily.",
        authentication_required=True,
        credential_role="bidder_a",
        scenarios=["Open room"],
    )
    scenario = Scenario(
        name="Open room",
        description="Open the protected auction room after sign-in.",
        scenario_type=ScenarioType.FUNCTIONAL,
        required_persona="Bidder A",
        target_pages=["/room"],
        expected_outcome="The auction room opens.",
    )
    manager = FakeBrowserManager()

    records, _ = await BrowserExecutionWorker(
        browser_manager_factory=lambda: manager
    ).execute(
        target=target,
        scenarios=[scenario],
        application_map=app_map,
        personas=[persona],
        credentials={
            "bidder_a": ResolvedCredential(
                "bidder_a", username="bidder-a", password="test-password"
            )
        },
    )

    page = manager.browser.contexts[0].pages[0]
    assert ("fill", "#email", "bidder-a") in page.events
    assert ("fill", "#passcode", "test-password") in page.events
    assert ("click", 'button[data-testid="sign-in"]') in page.events
    assert [record.method for record in records] == ["LOGIN", "NAVIGATE"]
    assert all(record.success for record in records)


@pytest.mark.asyncio
async def test_authenticated_persona_fails_clearly_without_resolved_credentials():
    target = Target(
        name="Example",
        target_url="https://example.com",
        objective="Sign in before opening the auction room.",
        credential_refs={"bidder_a": "A"},
    )
    persona = Persona(
        name="Bidder A",
        persona_type=PersonaType.AUTHENTICATED_USER,
        description="Auction bidder.",
        behavior_description="Places bids steadily.",
        authentication_required=True,
        credential_role="bidder_a",
        scenarios=["Open room"],
    )
    scenario = Scenario(
        name="Open room",
        description="Open the protected auction room.",
        scenario_type=ScenarioType.FUNCTIONAL,
        required_persona="Bidder A",
        target_pages=["/room"],
        expected_outcome="The auction room opens.",
    )

    records, _ = await BrowserExecutionWorker(
        browser_manager_factory=FakeBrowserManager
    ).execute(
        target=target,
        scenarios=[scenario],
        personas=[persona],
        credentials={},
    )

    assert len(records) == 1
    assert records[0].method == "LOGIN"
    assert not records[0].success
    assert "No credential resolved" in records[0].error
