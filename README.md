<p align="center">
  <img src="assets/Kakarot%20Logo.png" alt="Kakarot logo" width="240">
</p>

<h1 align="center">Kakarot</h1>

<p align="center">
  <strong>Autonomous AI application testing, user-flow validation, and step-ramp capacity simulation platform</strong>
</p>

<p align="center">
  AI agents explore, plan, and diagnose · Deterministic Python executes, bounds, and validates
</p>

---

## Why Kakarot Exists

Traditional load-testing tools generate raw HTTP traffic and measure response times, but they **do not understand what your application does**. They don't know how to sign in through a UI modal, select dropdown options, distinguish an invalid negative action from a valid checkout/bid, or explain in plain English *why* an endpoint broke at 60 concurrent users.

**Kakarot bridges intelligent functional QA and realistic load testing:**

1. **You provide only a target URL, objective, and safe traffic bounds** (plus optional test accounts, OpenAPI URL, or Postman collection).
2. **AI agents explore and map your app**, discover pages, forms, APIs, and WebSockets, and propose realistic user personas and positive/negative/load scenarios.
3. **You review and approve the test plan** before a single load request runs.
4. **Deterministic engines execute safely** using Playwright browsers, `httpx` step-ramp concurrency workers, and `websockets`—never calling an LLM for every click or HTTP hit.
5. **Kakarot pinpoints your real capacity limit** (how many concurrent users run smoothly vs. where latency or errors break) and generates a human-readable health report exportable as **PDF** or **JSON**.

> **Project status:** Active production pilot. The full backend orchestration pipeline is covered by **132 automated backend tests**, and the React + TypeScript dashboard builds cleanly with Vite and runs on **Vercel + Oracle Cloud (Docker + Caddy HTTPS) + Supabase Auth**.

---

## Dashboard Preview

### 1. Launch New Testing Campaign (3-Step Setup)
Configure a target URL, choose a load goal preset (`Quick Smoke`, `Capacity Probe`, `Heavy Stress`, or custom bounds up to 500 VUs / 200 RPS), enable step-ramp capacity discovery, add test login accounts with role isolation, or upload a Postman v2.0/v2.1 collection.

![Kakarot Campaign Launcher](assets/screenshot-launcher.png)

### 2. Autonomous Discovery & Grounded Test Plan
Inspect the discovered pages, API routes, WebSockets, behavioral user personas, and evidence-grounded test scenarios before approving execution.

![Kakarot App Map and Test Plan](assets/screenshot-plan.png)

### 3. Plain-English AI Report, Capacity KPIs & PDF Export
View at-a-glance health verdicts, safe concurrent user limits, response percentiles, validation gate statuses, and export directly to **PDF** or **JSON**.

![Kakarot Validation and AI Report](assets/screenshot-report.png)

### 4. Root Causes, Validation Gates & LLM Gateway Telemetry
Drill into bottlenecks, root causes, deterministic pass/fail assertions, and live multi-provider LLM circuit-breaker health.

![Kakarot Root Causes and LLM Gateway](assets/screenshot-gateway.png)

---

## What Kakarot Can Do Now

### 1. Autonomous Discovery & Application Mapping (`app/agents/discovery/`)
- **Playwright Browser Crawling (`WebsiteExplorer`):** Crawls pages strictly within `Target.allowed_domains`, handles authenticated sign-in during discovery (`login_credential`), and extracts `<form>` fields as well as standalone SPA `<input>`, `<select>` (with option lists), and `<textarea>` controls.
- **Network & Postman Seeding (`NetworkObserver`, `postman_parser.py`):** Captures XHR/fetch traffic and WebSocket connections while filtering out third-party noise (analytics, external BaaS sockets) outside `allowed_domains`. Optionally imports **Postman Collection v2.0/v2.1 `.json`** files and OpenAPI specs.
- **Anti-Hallucination Grounding (`ApplicationMapper`):** Validates every discovered page, endpoint, and WebSocket against observed evidence and strips invented surfaces.

### 2. Grounded Test & Persona Planning (`app/agents/planning/`)
- **Scenario & Workflow Generation (`PlanningEngine`):** Produces functional, positive, negative, edge-case, and load scenarios ordered by topological `WorkflowDependency` rules.
- **Behavioral Personas & Bounded Workload:** Assigns distinct user personas (`credential_role`, virtual user share, RPS share) and clamps total concurrency/throughput/duration strictly within `Target` safety caps.

### 3. Multi-Engine Execution & Capacity Probing (`app/execution/`)
- **Browser Worker (`BrowserExecutionWorker`):** Launches isolated Playwright contexts per authenticated persona, supports modal/drawer sign-in triggers, smart `<select>` handling, `localStorage`/`sessionStorage` JWT extraction, and cookie harvesting.
- **HTTP Step-Ramp Worker (`HttpLoadWorker`):** Executes concurrent `httpx` traffic (`step_ramp` across 25% → 50% → 75% → 100% stages, or `steady` load) with per-persona Bearer tokens/cookies and RPS pacing up to `500` VUs / `200` RPS.
- **WebSocket Worker (`WebSocketWorker`):** Verifies WebSocket handshakes, message sends, and connection latency within `allowed_domains`.
- **Capacity Profiling (`ExecutionCoordinator`):** Computes `CapacityProfile` (`recommended_max_concurrent_users`, `breaking_point_users`, per-stage `p95` latency and error rates) alongside `p50`/`p95`/`p99` metrics and accurate `ui_ok` vs. HTTP status breakdowns.

### 4. Security, Auth & Safety Guardrails (`app/agents/safety.py`, `app/api/dependencies.py`, `app/campaigns/secrets_crypto.py`)
- **Pre-Execution Safety Gate:** Requires non-empty `allowed_domains`, explicit opt-in (`allow_production=True`) for production targets, and strict workload/URL scope checks.
- **SSRF Protection:** Always blocks cloud metadata endpoints (`169.254.169.254`, `metadata.google.internal`, link-local IPs) and automatically blocks loopback/private/internal targets when `APP_ENV=production`.
- **Encrypted Credential Vault (`campaign_secrets`):** Test-account credentials entered in the UI are encrypted at rest with **Fernet** (`cryptography`), stored separately from LangGraph checkpoints, cascade-deleted with the campaign, and never returned in API responses or reports.
- **Authentication & User Isolation:** Supports zero-prompt **Anonymous Supabase Auth** (or Google/Email OAuth) plus optional `APP_API_KEY` header authentication, isolating campaigns per `owner_id` and enforcing `MAX_ACTIVE_CAMPAIGNS_PER_USER`.

### 5. Deterministic Validation & Reporting (`app/analysis/`)
- **Deterministic Validator:** Checks execution coverage, `5xx` errors, overall error rate thresholds, negative/edge-case handling, endpoint `p95` latency SLOs, and WebSocket health.
- **AI Report Generator + PDF Export:** Produces executive summaries, key findings, bottlenecks, root causes, and actionable fixes (with deterministic fallback if LLM providers are unavailable), plus one-click **PDF** (`jsPDF` lazy-loaded on export) and **JSON** downloads.

### 6. Multi-Provider LLM Gateway & Resilient Checkpointing (`app/llm/`, `app/campaigns/`)
- Routes requests across **Groq**, **Google Gemini**, **OpenRouter**, and **Cloudflare Workers AI** with automatic fallback, exponential backoff with jitter, per-provider circuit breakers (`CLOSED` / `OPEN` / `HALF_OPEN`), and JSON repair.
- Persists LangGraph workflow state in SQLite WAL mode (`AsyncSqliteSaver`), prevents duplicate starts/approvals via `BEGIN IMMEDIATE` CAS transitions + per-campaign locks, and supports `/cancel`, `/retry`, and startup recovery.

---

## How to Use Kakarot

1. **Create a Campaign:** Expand **Launch New Testing Campaign** on the dashboard, enter your **Website URL** (e.g. `https://staging.example.com`) and what you want to verify (or pick an objective preset).
2. **Choose Capacity Goal:** Pick **Quick Smoke** (`5 users · 15s`), **Capacity Probe** (`25 users · 30s`), **Heavy Stress** (`60 users · 45s`), or **Custom Limits** (`1–500` VUs, `1–200` RPS). Keep **Step-ramp to find capacity limit** checked to discover your breaking point.
3. **Add Sign-In Accounts *(optional)*:** Toggle **This website requires login / sign-in** if your app has authentication. Label each **Role** (e.g. `customer`, `bidder`, `admin`) and enter test credentials (or an `env:VAR_NAME` reference).
4. **Import API Specs *(optional)*:** Open **Advanced Options, Postman & OpenAPI Import** to upload a Postman `.json` collection, link an OpenAPI spec, or add extra **Allowed Domains** (for separate API hosts).
5. **Run Discovery:** Open your campaign card and click **Start Discovery**. Kakarot explores the site and pauses at `awaiting_approval`.
6. **Review & Approve:** Inspect **App Map & Test Plan** (pages, endpoints, personas, scenarios), then pulse **Approve & Execute** twice to confirm launch.
7. **Read Results & Export:** Once finished, check **Safety & Load Telemetry** and **Validation & AI Report** for your **Safe Concurrent Users** limit, breaking point, findings, and click **Export PDF** or **Download JSON**.

---

## Architecture & Workflow Lifecycle

```text
React + Vite Dashboard (Vercel)
        │  Supabase JWT (Authorization: Bearer ...)
        ▼
FastAPI + LangGraph Backend (Oracle Cloud VM · Docker + Caddy HTTPS)
        │
        ├── POST /campaigns              ──► Save Target + encrypted campaign_secrets
        ├── POST /campaigns/{id}/discover ─► Discovery (Playwright + Network + Postman)
        │                                       └─► ApplicationMapper → PlanningEngine
        ├── GET  /campaigns/{id}/plan    ◄── Human Approval Gate (awaiting_approval)
        ├── POST /campaigns/{id}/approve ──► Safety Gate (Scope, SSRF, Bounds)
        │                                       └─► Browser + HTTP Step-Ramp + WS Workers
        │                                              └─► Validator → AI Report
        └── GET  /campaigns/{id}/report  ──► Validation Gates + CapacityProfile + PDF/JSON
```

---

## Tech Stack

- **Frontend:** React 19, TypeScript, Vite, Tailwind CSS v4, Framer Motion, Lucide Icons, `jsPDF`, `@supabase/supabase-js`
- **Backend & Orchestration:** Python 3.12, FastAPI, Pydantic v2, LangGraph (`langgraph-checkpoint-sqlite`), `aiosqlite` (SQLite WAL), `PyJWT`, `cryptography`
- **Execution Engines:** Playwright (Chromium), `httpx`, `websockets`
- **LLM Providers:** Groq, Google Gemini, OpenRouter, Cloudflare Workers AI
- **Deployment:** Vercel (Frontend CDN), Oracle Cloud VM + Docker + Caddy (HTTPS Backend), GitHub Actions + OCIR (Multi-Arch CI/CD), Supabase Auth
- **Testing:** `pytest`, `pytest-asyncio` (**132 automated backend tests**)

---

## Local Development Setup

### Prerequisites
- **Python 3.11+** (tested on `3.12.2`)
- **Node.js 20+** and `npm`
- At least one LLM provider API key (Groq, Gemini, OpenRouter, or Cloudflare)

### 1. Backend (`backend/`)

**Windows PowerShell:**
```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m playwright install chromium
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
cp .env.example .env
```

Edit `backend/.env` with at least one LLM key (leave `APP_API_KEY`, `SUPABASE_URL`, and `SUPABASE_JWT_SECRET` empty for frictionless local open dev mode), then start FastAPI:
```powershell
uvicorn app.main:app --reload
```
Backend runs at `http://127.0.0.1:8000` (Swagger docs at `http://127.0.0.1:8000/docs`).

### 2. Frontend (`frontend/`)
```powershell
cd frontend
npm install
npm run dev
```
Vite serves the dashboard at `http://localhost:5173` and proxies `/api` requests to `http://127.0.0.1:8000`.

---

## Cloud Deployment (Vercel + Oracle Cloud + GitHub Actions)

Kakarot includes production deployment files for running the static SPA on **Vercel** and the Playwright-capable FastAPI backend in a single container behind **Caddy HTTPS** on **Oracle Cloud**:

- [`backend/Dockerfile`](backend/Dockerfile) & [`backend/.dockerignore`](backend/.dockerignore) — Packages Python 3.12, dependencies, Playwright Chromium, and single-worker Uvicorn (`--workers 1` for SQLite + in-process campaign locks).
- [`docker-compose.yml`](docker-compose.yml) — Runs `kakarot-api` (with persistent `./data:/app/data:Z` for Oracle Linux SELinux compatibility) and `caddy:2-alpine` on ports `80`/`443`.
- [`Caddyfile`](Caddyfile) — Terminates automatic Let's Encrypt HTTPS for `{$KAKAROT_DOMAIN}` and proxies to `kakarot-api:8000`.
- [`.github/workflows/deploy-backend.yml`](.github/workflows/deploy-backend.yml) — Builds multi-architecture (`linux/amd64,linux/arm64`) images remotely in GitHub Actions, pushes to **Oracle Container Registry (OCIR)**, and deploys to `/opt/kakarot` on the Oracle VM.

### Deployment Checklist
1. **Oracle VM:** Open TCP `80` and `443` in OCI VCN Security List and VM firewall (`firewalld`/`iptables`), point an `A` record to your VM IP, install Docker + Compose, and populate `/opt/kakarot/.env` (`KAKAROT_DOMAIN`, `KAKAROT_IMAGE`, `APP_ENV=production`, `DEBUG=false`, `DATABASE_PATH=/app/data/kakarot.db`, `KAKAROT_SECRET_KEY`, `SUPABASE_URL`, `SUPABASE_JWT_SECRET`, `CORS_ORIGINS`, and LLM keys).
2. **GitHub Actions Secrets:** Configure `OCIR_REGISTRY`, `OCIR_REPO_PREFIX`, `OCIR_USERNAME`, `OCIR_TOKEN`, `OCI_VM_HOST`, `OCI_VM_USER`, and `OCI_SSH_KEY` (plus optional repo variable `OCI_DOCKER_PLATFORM=linux/amd64` on x86 VMs for faster native builds).
3. **Supabase Auth:** Enable **Allow anonymous sign-ins** (and/or Google OAuth) in Supabase → Authentication → Sign In / Providers, and configure your Vercel URL under **URL Configuration**.
4. **Vercel Frontend:** Import the repo with **Root Directory** = `frontend`, Framework = `Vite`, and set `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_ANON_KEY`.

---

## API Routes

### Health & LLM Gateway

| Route | Purpose |
| --- | --- |
| `GET /` | Basic service information |
| `GET /api/v1/health`, `GET /health` | Public health check (reports `auth_mode`: `supabase`, `api_key`, or `open`) |
| `POST /api/v1/llm/generate` | Generate text through the LLM gateway |
| `POST /api/v1/llm/generate-structured` | Generate schema-validated JSON with automatic repair |
| `GET /api/v1/llm/providers/health` | Provider and circuit-breaker status |
| `GET /api/v1/llm/providers/metrics` | Per-provider metrics |
| `GET /api/v1/llm/providers/requests/metrics` | Logical request metrics |
| `GET /api/v1/llm/providers/observability` | Combined health and metrics snapshot |

### Campaigns & Autonomous Testing

| Route | Purpose |
| --- | --- |
| `POST /api/v1/campaigns` | Create a campaign for a `Target` and encrypted `test_accounts` (`201`) |
| `GET /api/v1/campaigns` | List campaigns owned by the current user |
| `GET /api/v1/campaigns/{campaign_id}` | Get campaign metadata, status, stage, and retry count |
| `DELETE /api/v1/campaigns/{campaign_id}` | Delete an inactive campaign, checkpoints, and vault secrets |
| `POST /api/v1/campaigns/{campaign_id}/discover` | Start background discovery and planning (`202`) |
| `GET /api/v1/campaigns/{campaign_id}/plan` | Inspect `ApplicationMap`, scenarios, personas, dependencies, and workload |
| `POST /api/v1/campaigns/{campaign_id}/approve` | Approve (`202` async execution) or reject (`200`) a paused campaign |
| `POST /api/v1/campaigns/{campaign_id}/retry` | Retry a failed or interrupted campaign from its last checkpoint (`202`) |
| `POST /api/v1/campaigns/{campaign_id}/cancel` | Cancel an active campaign and mark it `interrupted` |
| `GET /api/v1/campaigns/{campaign_id}/results` | Inspect safety check, execution telemetry, and `CapacityProfile` |
| `GET /api/v1/campaigns/{campaign_id}/report` | Inspect validation gates and final AI-generated report |

---

## Configuration

All environment settings are documented in [`backend/.env.example`](backend/.env.example):

| Setting | Description |
| --- | --- |
| `APP_ENV`, `DEBUG` | Runtime environment (`development` vs `production`) and FastAPI debug flag |
| `SUPABASE_URL`, `SUPABASE_JWT_SECRET` | Supabase project URL (JWKS) and optional HS256 secret for user authentication |
| `MAX_ACTIVE_CAMPAIGNS_PER_USER` | Maximum simultaneous active campaigns per user (`2` by default) |
| `APP_API_KEY` | Optional shared API key (`X-Kakarot-Key` / Bearer) for automation or private deployments |
| `KAKAROT_SECRET_KEY` | Passphrase/Fernet key used to encrypt `campaign_secrets` at rest |
| `BLOCK_PRIVATE_NETWORK_TARGETS` | Override SSRF private/loopback blocking (`true` automatically when `APP_ENV=production`) |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins (e.g. your Vercel URL) |
| `DATABASE_PATH` | SQLite database path for campaigns, encrypted secrets, and LangGraph checkpoints |
| `DEFAULT_LLM_PROVIDER`, `LLM_FALLBACK_PROVIDERS` | Primary provider (`groq`) and comma-separated fallback order |
| `GROQ_API_KEY`, `GOOGLE_AI_STUDIO_API_KEY`, `OPENROUTER_API_KEY`, `CLOUDFLARE_*` | LLM provider credentials |
| `LLM_MAX_RETRIES`, `LLM_CIRCUIT_*`, `LLM_REQUEST_TIMEOUT_SECONDS` | Gateway retry, circuit-breaker, and HTTP timeout controls |
| `CAMPAIGN_DISCOVERY_TIMEOUT_SECONDS`, `CAMPAIGN_AUTO_RECOVER_ON_STARTUP` | Discovery execution timeout and startup checkpoint recovery toggle |

---

## Tests

From `backend/`:
```powershell
python -m pytest -v
```
**132 automated backend tests** cover the LLM gateway, circuit breakers, structured output repair, target & safety/SSRF guardrails, Postman parsing, encrypted secret vault, Supabase JWT isolation & active-run quotas, Playwright discovery/workflow execution, step-ramp capacity aggregation, validation, and AI reporting.

From `frontend/`:
```powershell
npm run build
```
Runs strict TypeScript checking (`tsc -b`) and builds the production bundle (`dist/`).

---

## Repository Layout

```text
.github/workflows/
  deploy-backend.yml        Remote multi-arch Docker build (OCIR) & VM deploy workflow
assets/                     Logo and dashboard screenshots
backend/
  Dockerfile                Backend container image with Playwright Chromium
  .dockerignore             Excludes local venv, .env, DBs, and tests from Docker builds
  app/
    agents/
      core/                 LangGraph state, scope-filtered discovery/execution nodes, graph
      discovery/            Playwright explorer, network observer, Postman parser, mapper
      planning/             Scenario & persona planning engine and grounding
      schemas/              Target, discovery, application, scenario, persona, execution, analysis
      safety.py             Deterministic safety gate, allowed-domains & SSRF guardrails
    analysis/               Deterministic validator and LLM report generator
    api/
      dependencies.py       Supabase JWT + API key auth dependency
      routes/               FastAPI endpoints (health, llm, providers, campaigns)
    campaigns/              SQLite database, encrypted secrets vault, repository, service, task manager
    core/                   Settings, logging, and request ID middleware
    execution/              Credential resolver, browser, HTTP step-ramp, and WebSocket workers
    llm/                    Gateway, providers, retries, circuit breaker, structured output, metrics
  tests/                    132 automated backend pytest cases
frontend/
  src/
    api/client.ts           Session-aware API client (Supabase Bearer + API key fallback)
    components/             AuthGate, CreateCampaignForm, CampaignDetail, GatewayObservabilityPanel
    lib/supabase.ts         Supabase client initialization
    utils/pdfReport.ts      Lazy-loaded jsPDF report generator
Caddyfile                   Automatic HTTPS reverse proxy configuration
docker-compose.yml          Production backend + Caddy composition
LICENSE                     Apache License 2.0
```

---

## Development Principles

- Let AI help explore, plan, and interpret; use deterministic Python to execute traffic, enforce safety bounds, and validate outcomes.
- Keep test runs bounded and target authorized test accounts and staging systems.
- Require human review before executing generated scenarios.
- Preserve evidence grounding: reject unverified endpoints, pages, or optimistic verdicts.

## License

This project is licensed under the **Apache License, Version 2.0** — see the [`LICENSE`](LICENSE) file for details.
