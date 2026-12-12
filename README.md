<p align="center">
  <img src="assets/Kakarot%20Logo.png" alt="Kakarot logo" width="220">
</p>

<p align="center">
  <strong>AI-powered multi-agent application testing and load simulation platform</strong>
</p>

Kakarot is an early-stage project exploring how AI-assisted application understanding can work alongside reliable, controlled test execution. The long-term goal is to help developers explore application workflows, plan realistic scenarios, simulate user behavior, validate outcomes, and understand performance issues.

> **Project status:** Active development. The repository currently contains a FastAPI backend foundation, a multi-provider LLM gateway, request and provider metrics, health monitoring, structured-output helpers, and initial agent data schemas. Autonomous browser agents, load generation, distributed execution, and a production dashboard are future work; the product vision below is not a claim that those features are implemented.

## Why Kakarot?

Traditional load tools can generate traffic and report response times, but they usually need workflows and expected outcomes to be defined separately. Kakarot aims to combine those capabilities:

- Use AI to help explore an application and propose useful test scenarios.
- Keep test execution and validation deterministic where possible.
- Model varied user personas and workflows instead of identical requests.
- Measure reliability and performance under controlled concurrency.
- Summarize functional failures and performance results in a clear report.

## Current foundation

- FastAPI application with versioned API routes.
- LLM gateway with provider adapters for Groq, OpenRouter, Cloudflare Workers AI, and Google Gemini.
- Configurable default and fallback providers.
- Retry, health-monitoring, and circuit-breaker foundations.
- Request IDs, centralized logging, provider metrics, and request metrics.
- Pydantic schemas for target applications, scenarios, personas, and campaigns.
- Early structured-output support and backend tests.

## Planned direction

The first end-to-end demo is intended to target an authorized staging application, such as an IPL auction app:

1. Configure the target URL and test environment.
2. Explore the site and identify relevant workflows.
3. Generate scenarios and personas for developer review.
4. Execute approved workflows with browser automation and controlled API traffic.
5. Validate application behavior and report functional and performance results.

### Multi-agent system vision

Kakarot is designed around specialized agents that coordinate through a controlled workflow. These agents are part of the planned product architecture; they are not all implemented yet.

- **Website Explorer Agent:** Maps pages, controls, and user journeys.
- **Scenario Planner Agent:** Proposes positive, negative, and edge-case tests.
- **Persona Agent:** Creates distinct user profiles and behavior patterns.
- **Execution Agents:** Carry out approved browser or API workflows using deterministic tools.
- **Validation Agent:** Checks expected outcomes, including rules that matter to the application.
- **Analysis Agent:** Summarizes failures, performance measurements, and possible causes.

The LLM is intended to plan and interpret tests, while deterministic code performs actions and checks results. This keeps execution more predictable and avoids using an LLM for every click or request.

Future platform work may include Playwright-based exploration, HTTP and WebSocket load engines, isolated workers, persistent run history, a dashboard, and deployment infrastructure.

## Tech stack

- **Backend:** Python, FastAPI, Pydantic, HTTPX
- **LLM integrations:** Groq, OpenRouter, Cloudflare Workers AI, Google Gemini
- **Planned execution:** Playwright, HTTPX or Locust, Python asyncio, WebSockets
- **Planned infrastructure:** PostgreSQL, Redis, Docker, Prometheus, Grafana, OpenTelemetry

## Getting started

### Requirements

- Python 3.11 or newer
- An API key for at least one supported LLM provider (optional for starting the API, required for provider-backed generation)

### Windows PowerShell

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` and add the credentials for the provider(s) you want to use. Keep `.env` private; it is excluded from Git.

Start the API from the `backend` directory:

```powershell
uvicorn app.main:app --reload
```

The API runs at `http://127.0.0.1:8000`. FastAPI's interactive API docs are at `http://127.0.0.1:8000/docs`.

### macOS / Linux

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

Add provider credentials to `backend/.env`, then run:

```bash
uvicorn app.main:app --reload
```

## API routes

| Route | Purpose |
| --- | --- |
| `GET /` | Basic service information |
| `GET /api/v1/health` | Backend health check |
| `POST /api/v1/llm/generate` | Generate text through the configured LLM gateway |
| `GET /api/v1/llm/providers/health` | Provider and circuit-breaker status |
| `GET /api/v1/llm/providers/metrics` | Per-provider metrics |
| `GET /api/v1/llm/providers/requests/metrics` | Logical request metrics |
| `GET /api/v1/llm/providers/observability` | Combined health and metrics snapshot |

## Configuration

The main settings are in `backend/.env.example`:

| Setting | Description |
| --- | --- |
| `DEFAULT_LLM_PROVIDER` | Provider selected when a request does not specify one |
| `LLM_FALLBACK_PROVIDERS` | Comma-separated fallback provider order |
| `LLM_MAX_RETRIES` | Number of retries for retryable provider failures |
| `LLM_RETRY_INITIAL_DELAY` | Initial exponential backoff delay in seconds |
| `LLM_RETRY_MAX_DELAY` | Maximum backoff delay in seconds |
| `GROQ_API_KEY` | Groq credential |
| `OPENROUTER_API_KEY` | OpenRouter credential |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Cloudflare Workers AI credentials |
| `GOOGLE_AI_STUDIO_API_KEY` | Google AI Studio credential |

Only providers with the required credentials are registered at startup.

## Tests

From `backend`, run the automated suite with:

```powershell
python -m pytest
```

The suite is under `backend/tests`. Some older standalone scripts are also present in `backend/`; run those directly only when needed.

## Repository layout

```text
assets/                 Project branding
backend/
  app/
    agents/schemas/     Early application, scenario, persona, and campaign schemas
    api/routes/         FastAPI endpoints
    core/               Configuration, logging, and request context
    llm/                Gateway, providers, retries, health, and metrics
  tests/                Backend automated tests
docs/                   Project documentation
frontend/               Frontend work area
```

## Development principles

- Let AI help plan behavior; use predictable code to execute and validate it.
- Keep test runs bounded and use authorized test accounts and staging systems.
- Treat generated scenarios as proposals for developer review.
- Measure provider and application behavior so failures can be investigated.

## Contributing

Kakarot is under active development. Before opening a pull request, describe the change and its current status, keep credentials out of commits, and run the relevant backend tests.

## License

No license has been added yet. Until one is chosen, the repository does not grant standard open-source reuse rights.
