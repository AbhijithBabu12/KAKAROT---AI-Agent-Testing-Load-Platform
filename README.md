<p align="center">
  <img src="assets/Kakarot%20Logo.png" alt="Kakarot logo" width="220">
</p>

<p align="center">
  <strong>AI-powered multi-agent application testing and load simulation platform</strong>
</p>

Kakarot combines LLM-driven application understanding and test planning with deterministic browser, HTTP, and WebSocket execution engines. Developers provide an authorized target URL, testing objective, credential references, and safety limits, and Kakarot explores the application, proposes grounded scenarios and user personas for human approval, executes controlled traffic, validates behavior, and produces a root-cause report.

> **Project status:** Active development. The backend campaign pipeline—LLM Gateway, Playwright + network + Postman discovery, grounded scenario & persona planning, human approval gate, deterministic safety checks, multi-engine execution with step-ramp capacity probing, validation, AI report generation, and SQLite checkpoint recovery—is implemented and covered by **127 automated backend tests**. The React dashboard is implemented with campaign management, concurrent-capacity reporting, PDF/JSON report exports, and observability views. No cloud deployment configuration is checked in yet; the deployment section below describes a first hosted setup. Staging validation and distributed multi-worker scale-out remain future work.

## Why Kakarot?

Traditional load tools generate traffic and measure latency, but do not understand application workflows or validate domain behavior. Kakarot separates **intelligence** from **execution**:

- **AI plans and interprets:** LLM agents map discovered UI/API surfaces into positive, negative, edge-case, and load scenarios, user personas, and root-cause summaries.
- **Deterministic Python executes and validates:** Playwright, `httpx`, and `websockets` run repeatable, bounded traffic without calling an LLM on every click or request.
- **Evidence-grounded & safe:** Scenarios without observed `ApplicationMap` evidence are rejected, production runs require explicit opt-in, and load never exceeds target VU/RPS/duration caps.

## Implemented features

### 1. Multi-Provider LLM Gateway & Structured Output
- FastAPI backend with request ID tracing (`X-Request-ID`) and centralized logging.
- Provider adapters for **Groq**, **OpenRouter**, **Cloudflare Workers AI**, and **Google Gemini**.
- Automatic provider fallback (Groq first, then Gemini, OpenRouter, and Cloudflare by default), exponential backoff with jitter & `Retry-After` handling, and per-provider circuit breakers (`CLOSED` / `OPEN` / `HALF_OPEN`).
- `LLMGateway.generate_structured(...)` with native JSON mode, JSON extraction, Pydantic schema validation, automatic repair retries, and `400` text-mode fallback.
- Provider health, per-provider metrics, and logical request observability endpoints.

### 2. Autonomous Discovery & Application Mapping
- Playwright-based `WebsiteExplorer` (`app/agents/discovery/`) constrained strictly to `Target.allowed_domains`, with optional authenticated sign-in during discovery (`login_credential`) and extraction of standalone SPA inputs and `<select>` option lists outside `<form>` tags.
- Optional **Postman Collection (v2.0/v2.1)** import (`postman_parser.py`) to seed API discovery alongside browser `NetworkObserver` captures.
- Extracts interactive DOM elements (pages, forms, buttons, headings, links) and captures XHR/fetch HTTP requests, responses, and WebSocket connections (`NetworkObserver`).
- `ApplicationMapper` converts captured evidence into a structured `ApplicationMap` and deterministically rejects any LLM-invented endpoints, pages, or WebSockets.

### 3. Grounded Scenario & Persona Planning
- `PlanningEngine` (`app/agents/planning/`) generates functional, positive, negative, edge-case, and load scenarios, behavioral `Persona` profiles, and `WorkflowDependency` graphs.
- Enforces `ApplicationMap` evidence grounding (recording rejected hallucinations in `rejected_scenarios`), topologically orders scenarios by dependencies and priority, and caps `WorkloadModel` allocations within `Target` VU/RPS/duration limits.
- Functional browser plans use explicit, schema-checked actions (`navigate`, `fill`, `click`, `select`, and assertions) with selectors grounded in discovered form controls and buttons.

### 4. Resilient Orchestration & Persistence (Milestone A)
- LangGraph workflow (`discovery → planning → approval → safety → execution → validation → analysis`) persisted with `AsyncSqliteSaver` checkpoints and SQLite (`aiosqlite` in WAL mode) campaign metadata.
- Background task management (`CampaignTaskManager`) with graceful shutdown and HTTP `202 Accepted` async endpoints for `/discover`, `/retry`, and approved `/approve` execution.
- Atomic SQLite `BEGIN IMMEDIATE` Compare-And-Swap state transitions (`transition_status`) + per-campaign `asyncio.Lock` preventing concurrent duplicate starts or approvals (`409 Conflict`).
- Timeout protection, `CancelledError` persistence (`interrupted`), `POST /retry` stage recovery, `POST /cancel`, and startup checkpoint reconciliation (`recover_interrupted_campaigns`).

### 5. Safety Gate & Multi-Engine Execution
- Deterministic `evaluate_campaign_safety(...)` verifying `allowed_domains`, production opt-in (`allow_production`), `WorkloadModel` bounds, and scenario/WebSocket target URLs before execution.
- `CredentialResolver` resolving direct test-account secrets stored in SQLite `campaign_secrets` (never stored in LangGraph checkpoints or returned by API responses) as well as `env:` references in memory only.
- `ExecutionCoordinator` (`app/execution/`) combining:
  - `BrowserExecutionWorker` (Playwright login with modal/drawer sign-in fallback, `<select>` auto-handling, `localStorage`/`sessionStorage` token extraction, isolated browser context per authenticated persona, and per-persona cookie extraction)
  - `HttpLoadWorker` (concurrent `httpx` persona workers supporting `step_ramp` concurrency probing up to `500` VUs and `steady` load, per-persona bearer tokens/cookies, RPS pacing, and positive vs negative status checks)
  - `WebSocketWorker` (`websockets` connectivity and message latency checks)
- Aggregates `p50`/`p95`/`p99` latency, RPS, clean status/UI counts (`ui_ok` vs HTTP status codes), per-endpoint metrics, and `CapacityProfile` (safe concurrent users and breaking point) into `ExecutionSummary`.

### 6. Deterministic Validation & AI Reporting
- `DeterministicValidator` (`app/analysis/validator.py`) checks execution coverage, HTTP `5xx` errors, overall error rate, functional vs negative/edge-case scenarios, per-endpoint `p95` latency SLOs, and WebSocket stability.
- `ReportGenerator` (`app/analysis/reporter.py`) combines exact metrics and validation checks with structured LLM analysis (`CampaignReport`), clamps optimistic verdicts on critical failures, and falls back deterministically if LLM providers fail.

## Workflow lifecycle

```text
POST /campaigns
      │
      ▼
POST /campaigns/{id}/discover  ──(202)──►  Discovery (Playwright + ApplicationMapper)
                                                  │
                                                  ▼
                                           Planning (Scenarios + Personas + WorkloadModel)
                                                  │
                                                  ▼
GET /campaigns/{id}/plan      ◄──────────  Human Approval Gate (awaiting_approval)
      │
      ▼
POST /campaigns/{id}/approve   ──(202)──►  Safety Gate → Execution (Browser + HTTP + WS)
                                                  │
                                                  ▼
                                           Validation → Analysis Report
                                                  │
                                                  ▼
GET /campaigns/{id}/results   &   GET /campaigns/{id}/report
```

## Tech stack

- **Backend & API:** Python 3.12, FastAPI, Pydantic v2, HTTPX, WebSockets
- **Agent Orchestration & Persistence:** LangGraph, `langgraph-checkpoint-sqlite`, `aiosqlite` (SQLite WAL)
- **Browser Automation:** Playwright (Chromium)
- **LLM Integrations:** Groq, OpenRouter, Cloudflare Workers AI, Google Gemini
- **Testing:** `pytest`, `pytest-asyncio`
- **Planned / Next:** First hosted deployment and staging validation, PostgreSQL, Redis Streams/Celery, distributed execution workers, Prometheus/Grafana/OpenTelemetry

### Frontend dashboard

The Vite + React + TypeScript dashboard in `frontend/` connects to the campaign and observability APIs. It uses a black, white, and lime palette built around the Kakarot wordmark, pairs Inter headings and body text with IBM Plex Mono telemetry, and includes:

- Ambient React Bits `PatternWaves` silk canvas behind the workspace, tuned to the Kakarot palette with cursor interaction and an edge fade.
- React Bits-inspired Magic Bento surfaces: KPI tiles, expandable panels, and telemetry boxes track the pointer with a lime edge glow, a cursor spotlight, and a click wave.
- Campaign overview KPIs that double as filters, plus campaign search (⌘/Ctrl+K), status filters, and last-sync telemetry.
- Progressive 3-step campaign launcher (`Target URL` with example placeholder, Load Goal presets with `step_ramp` probing, plain-English test-account sign-in or `env:` refs, and optional Postman Collection `.json` upload).
- Expandable campaign cards with discovery, approval/rejection, retry, cancellation, and confirmed deletion controls (active runs must be cancelled first).
- Application map, proposed scenarios/personas/workflow dependencies, rejected hallucination evidence, concurrent user capacity ladder (`recommended_max_concurrent_users` and breaking point), status-code breakdowns, validation checks, and user-friendly AI reports with **PDF** and **JSON** export.
- LLM provider health, circuit-breaker states, request metrics, and per-provider latency/fallback telemetry.
- Pulse confirmation for consequential actions, in-place card expansion, blurred crossfade icons, and pull-to-refresh past the top edge.

Run the dashboard in development mode from `frontend/` while the backend is running:

```powershell
npm install
npm run dev
```

Vite serves the dashboard at `http://localhost:5173` and proxies `/api` requests to `http://127.0.0.1:8000`. For a separately hosted API, set `VITE_API_BASE_URL` in a local `frontend/.env` file and add the dashboard origin to `CORS_ORIGINS` in `backend/.env`.

## Deployment

There is no cloud deployment configuration in this repository yet. For a first hosted version, deploy the dashboard as a Netlify static site and the FastAPI service as a separate Render web service. Keep the dashboard separate from the application you want Kakarot to test (for example, deploy Kakarot to a new Netlify site instead of replacing `meowth-smart.netlify.app`).

This setup is for a **single-instance pilot**. Kakarot currently stores campaign records and LangGraph checkpoints in the same SQLite database. The backend must use durable storage and run as one instance; the current code is not ready to scale across API instances or separate workers.

### 1. Push the repository to Git

Push this repository to GitHub or another Git provider that both Netlify and Render can access. Keep `.env` files, provider keys, and test-account credentials out of Git.

### 2. Deploy the backend on Render

In the [Render Dashboard](https://dashboard.render.com/), create a **Web Service** connected to this repository and set:

| Setting | Value |
| --- | --- |
| Root directory | `backend` |
| Runtime | Python 3 |
| Build command | `pip install -r requirements.txt && python -m playwright install --with-deps chromium` |
| Start command | `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Health check path | `/health` |

Add these values in the Render service's Environment settings, replacing the example origin with the actual dashboard URL:

```text
APP_ENV=production
DEBUG=false
DATABASE_PATH=/var/data/kakarot.db
CORS_ORIGINS=https://<your-kakarot-site>.netlify.app
LLM_FALLBACK_PROVIDERS=gemini,openrouter,cloudflare
```

Add at least one provider key there as a secret, such as `GROQ_API_KEY`. Add any test-account environment variables there too; the campaign form should contain only references such as `env:KAKAROT_BIDDER_A`, never passwords or API keys.

Attach a Render persistent disk mounted at `/var/data`. Render's filesystem is otherwise ephemeral, and its free web services do not support persistent disks. A disk-backed service is limited to one instance, which matches Kakarot's current SQLite design. Do not add replicas or autoscaling. See [Render persistent disks](https://render.com/docs/disks) and [Render's free-service limits](https://render.com/docs/free).

After the first deploy, open `https://<your-api>.onrender.com/health`; it should return HTTP 200. The API docs are at `https://<your-api>.onrender.com/docs`.

### 3. Deploy the dashboard on Netlify

In the [Netlify Dashboard](https://app.netlify.com/), create a **new site** from the same Git repository and set:

| Setting | Value |
| --- | --- |
| Base directory | `frontend` |
| Build command | `npm run build` |
| Publish directory | `dist` |

In the site's environment variables, set `VITE_API_BASE_URL` to `https://<your-api>.onrender.com`, then deploy or trigger a new deploy. Vite embeds this value into the frontend bundle during the build, so changing it requires a rebuild. Update the backend's `CORS_ORIGINS` to the final Netlify site origin, with no trailing slash.

### 4. Verify the hosted setup

Open the Netlify dashboard URL, confirm its API health indicator is green, and create a low-limit staging campaign against an authorized target. Review the discovered map and plan before approving execution. Use production mode only for targets you own or are explicitly authorized to test, and start with conservative VU, RPS, and duration limits.

### Storage and scaling limits

- Keep the Render API service at one instance while `DATABASE_PATH` points to SQLite on a persistent disk. A local SQLite file cannot be shared safely by multiple service instances.
- Render persistent disks require a paid web service and prevent scaling that service to multiple instances. Free web services also spin down after inactivity, so they are not suitable for reliable, durable campaign processing.
- PostgreSQL is not a database URL that can be enabled by changing an environment variable: the campaign repository and LangGraph checkpointer currently use SQLite. Moving to multiple API instances requires migrating both persistence layers and replacing the in-process campaign task manager and locks with shared infrastructure.
- The backend generates browser and test traffic from its own service. Confirm the host permits outbound HTTPS and has enough CPU and memory for the browser and the campaign limits you configure.

Platform references: [Netlify Vite deployment](https://docs.netlify.com/build/frameworks/framework-setup-guides/vite/), [Netlify build environment variables](https://docs.netlify.com/build/configure-builds/environment-variables/), [Render FastAPI deployment](https://render.com/docs/deploy-fastapi), and [Render persistent disks](https://render.com/docs/disks).

## Getting started

### Requirements

- Python 3.11 or newer (tested on Python 3.12.2)
- An API key for at least one supported LLM provider (optional to boot the API, required for provider-backed LLM generation)

### Windows PowerShell

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
Copy-Item .env.example .env
```

Edit `backend/.env` and add the credentials for the provider(s) you want to use. Keep `.env` private; it is excluded from Git.

For authenticated test accounts, add one environment entry per account, for example `KAKAROT_BIDDER_A='{"username":"test-a@example.com","password":"..."}'`. In the campaign form, add a credential reference with role `bidder_a` and value `env:KAKAROT_BIDDER_A`. The planner assigns one matching account to each authenticated persona, and the executor keeps each account in a separate browser and HTTP session. One credential role supports one authenticated virtual user, so add a separate test account for each concurrent authenticated user you need. Discovery captures form selectors for the login flow; if it cannot find a login form or your site uses a nonstandard sign-in flow, the browser run reports a login failure and the flow needs explicit observed UI steps. Use dedicated test accounts and never submit real user credentials.

Start the API from the `backend` directory:

```powershell
uvicorn app.main:app --reload
```

The API runs at `http://127.0.0.1:8000` and interactive Swagger docs are at `http://127.0.0.1:8000/docs`.

### macOS / Linux

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
cp .env.example .env
```

Add provider credentials to `backend/.env`, then run:

```bash
uvicorn app.main:app --reload
```

## API routes

### Health & LLM Gateway

| Route | Purpose |
| --- | --- |
| `GET /` | Basic service information |
| `GET /api/v1/health`, `GET /health` | Backend health check |
| `POST /api/v1/llm/generate` | Generate text through the LLM gateway |
| `POST /api/v1/llm/generate-structured` | Generate schema-validated JSON with automatic repair |
| `GET /api/v1/llm/providers/health` | Provider and circuit-breaker status |
| `GET /api/v1/llm/providers/metrics` | Per-provider metrics |
| `GET /api/v1/llm/providers/requests/metrics` | Logical request metrics |
| `GET /api/v1/llm/providers/observability` | Combined health and metrics snapshot |

### Campaigns & Autonomous Testing

| Route | Purpose |
| --- | --- |
| `POST /api/v1/campaigns` | Create a new testing campaign for a `Target` (`201`) |
| `GET /api/v1/campaigns` | List all campaigns |
| `GET /api/v1/campaigns/{campaign_id}` | Get campaign metadata, status, stage, and retry count |
| `POST /api/v1/campaigns/{campaign_id}/discover` | Start background discovery and planning (`202`) |
| `GET /api/v1/campaigns/{campaign_id}/plan` | Inspect `ApplicationMap`, scenarios, personas, dependencies, and workload |
| `POST /api/v1/campaigns/{campaign_id}/approve` | Approve (`202` async execution) or reject (`200`) a paused campaign |
| `POST /api/v1/campaigns/{campaign_id}/retry` | Retry a failed or interrupted campaign from its last checkpoint (`202`) |
| `POST /api/v1/campaigns/{campaign_id}/cancel` | Cancel an active campaign and mark it `interrupted` |
| `GET /api/v1/campaigns/{campaign_id}/results` | Inspect safety check and execution telemetry results |
| `GET /api/v1/campaigns/{campaign_id}/report` | Inspect validation summary and final AI-generated report |

## Configuration

The main settings are in `backend/.env.example`:

| Setting | Description |
| --- | --- |
| `DEFAULT_LLM_PROVIDER` | Provider selected when a request does not specify one |
| `LLM_FALLBACK_PROVIDERS` | Comma-separated fallback provider order |
| `LLM_MAX_RETRIES` | Number of retries for retryable provider failures |
| `LLM_RETRY_INITIAL_DELAY` | Initial exponential backoff delay in seconds |
| `LLM_RETRY_MAX_DELAY` | Maximum backoff delay in seconds |
| `LLM_RETRY_JITTER` | Boolean equal jitter (`true`/`false`) or fractional jitter ratio (e.g. `0.2`) |
| `LLM_CIRCUIT_FAILURE_THRESHOLD` | Failures before opening a provider circuit breaker |
| `LLM_CIRCUIT_COOLDOWN_SECONDS` | Cooldown before probing an open circuit |
| `LLM_REQUEST_TIMEOUT_SECONDS` | HTTP client timeout for LLM provider calls |
| `DATABASE_PATH` | SQLite database path for campaigns and LangGraph checkpoints |
| `CAMPAIGN_DISCOVERY_TIMEOUT_SECONDS` | Timeout for background discovery/planning runs |
| `CAMPAIGN_AUTO_RECOVER_ON_STARTUP` | Automatically resume interrupted campaigns on server restart |
| `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `GOOGLE_AI_STUDIO_API_KEY` | Provider credentials (only configured providers are registered) |

## Tests

From `backend`, run the automated suite with:

```powershell
python -m pytest -v
```

All automated tests live under `backend/tests/` (**120 tests** covering LLM gateway/providers, circuit breaker, structured output, target validation, website explorer, application mapper, campaign persistence, concurrency/failure/checkpoint recovery, planning engine, execution workers, and validation/reporting).

## Repository layout

```text
assets/                     Project branding
backend/
  app/
    agents/
      core/                 LangGraph state, nodes, and campaign graph
      discovery/            Playwright explorer, network observer, application mapper
      planning/             Scenario & persona planning engine and grounding
      schemas/              Target, discovery, application, scenario, persona, planning, execution, analysis schemas
      safety.py             Deterministic pre-execution safety gate and domain guards
    analysis/               Deterministic validator and LLM report generator
    api/routes/             FastAPI endpoints (health, llm, providers, campaigns)
    campaigns/              SQLite database, atomic repository, service, task manager
    core/                   Configuration, logging, and request ID context
    execution/              Credential resolver, browser, HTTP, and WebSocket workers & coordinator
    llm/                    Gateway, providers, retries, circuit breaker, structured output, metrics
  tests/                    Backend automated pytest suite
docs/                       Project documentation
frontend/                   Vite, React, TypeScript campaign and observability dashboard
```

## Development principles

- Let AI help explore, plan, and interpret; use deterministic Python to execute traffic, enforce safety bounds, and validate outcomes.
- Keep test runs bounded and target authorized test accounts and staging systems.
- Require human review before executing generated scenarios.
- Preserve evidence grounding: reject unverified endpoints, pages, or optimistic verdicts.

## Contributing

Kakarot is under active development. Before opening a pull request, describe the change and its current status, keep credentials out of commits, and run `python -m pytest -v` in `backend/`.

## License

No license has been added yet. Until one is chosen, the repository does not grant standard open-source reuse rights.
