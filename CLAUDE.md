# CLAUDE.md — Travel-AI

## Overview

Travel-AI is an intelligent travel aggregation platform that uses a multi-agent AI system (Claude API) to search, compare, and recommend flights, hotels, and activities. It provides AI-driven chat, personalized recommendations, itinerary planning, and price monitoring with email alerts.

- **Owner**: Woodrow Shen (woodrow.shen@gmail.com)
- **License**: MIT
- **Stack**: Python FastAPI + Next.js 15 + PostgreSQL 16 + Redis 7 + Docker Compose
- **AI**: Anthropic Claude (multi-agent coordinator pattern)
- **Target audience**: Taiwanese travelers (default currency TWD, Asia-Pacific gateway hubs)

## Quick Start

```bash
# 1. Clone and enter the project
git clone <repo-url> && cd travel-ai

# 2. Copy environment file and fill in API keys
cp .env.example .env
# Edit .env: set GOOGLE_CLIENT_ID/SECRET, ANTHROPIC_API_KEY, RAPIDAPI_KEY, JWT_SECRET_KEY, SMTP creds

# 3. Start all services (dev mode with hot-reload)
docker compose up --build

# 4. Access the app
# Frontend: http://localhost:3000
# Backend:  http://localhost:8000
# API docs: http://localhost:8000/docs
# Health:   http://localhost:8000/health
```

## Project Structure

```
travel-ai/
├── backend/                          # FastAPI backend (Python 3.12)
│   ├── Dockerfile                    # Multi-stage: base → development → production
│   ├── pyproject.toml                # uv + hatchling
│   ├── alembic.ini + alembic/        # DB migrations (001_initial_schema, 002_add_preferred_language)
│   └── app/
│       ├── main.py                   # FastAPI app, CORS, router mounting
│       ├── config.py                 # pydantic-settings (reads .env)
│       ├── dependencies.py           # Auth guards: get_current_user, require_premium
│       ├── api/v1/                   # Route handlers (auth, search, compare, trips, chat, etc.)
│       ├── agents/                   # AI agents: base, coordinator, 5 specialists
│       │   └── tools/                # Agent tool implementations
│       ├── services/                 # Business logic layer
│       ├── clients/                  # External API clients (RapidAPI: Google Flights, Kiwi)
│       ├── lib/                      # Shared utilities (currency conversion, etc.)
│       ├── models/                   # SQLAlchemy ORM (12 models)
│       ├── schemas/                  # Pydantic request/response schemas
│       ├── db/                       # session.py (async engine), redis.py
│       └── templates/emails/         # Jinja2 email templates (4 templates)
├── frontend/                         # Next.js 15 + React 19
│   ├── Dockerfile                    # Multi-stage: base → development → builder → production
│   ├── package.json
│   ├── next.config.ts                # API proxy: /api/* → backend:8000/api/v1/*
│   └── src/
│       ├── app/                      # Pages: landing, search, compare, trip, chat, auth/callback, settings/*
│       ├── components/               # UI components (search, compare, chat, itinerary, layout, UserMenu)
│       ├── hooks/                    # useAuth, useSearch, useChat (SSE), useTrip, useCompare, useSubscription, usePreferences
│       ├── stores/                   # Zustand v5 stores (search, trip, chat, auth, compare, subscription, preferences)
│       ├── lib/                      # API client, utilities (cn helper)
│       └── types/                    # TypeScript type definitions
├── monitor/                          # Price monitoring daemon (Python 3.12)
│   ├── Dockerfile                    # Multi-stage: base → development → production
│   ├── pyproject.toml
│   └── app/
│       ├── main.py                   # Entry: init scheduler + start
│       ├── config.py                 # Monitoring settings (frequencies, thresholds)
│       ├── scheduler.py              # APScheduler: 3 jobs (scan, digest, cleanup)
│       ├── detector.py               # Bug fare / price drop anomaly detection
│       ├── notifier.py               # Notification dispatch (email sending + trigger conditions)
│       ├── clients/                  # RapidAPI clients (Google Flights, Kiwi), rate limiter (token bucket)
│       └── tasks/                    # price_scan, deal_digest, cleanup (implemented)
├── docker-compose.yml                # 5 services: backend, frontend, monitor, db, redis
├── docker-compose.override.yml       # Dev overrides: hot-reload, volume mounts, .env mount
├── docker-compose.tailscale.yml       # Self-hosting overlay (scripts/tailscale-up.sh)
├── docker-compose.prod.yml           # Production: Caddy proxy, no volumes, env vars only
├── .env.example                      # All required environment variables
├── .github/
│   ├── COMMIT_CONVENTION.md          # Conventional Commits + sign-off rules
│   └── workflows/
│       ├── test.yml                  # CI: lint + type-check + pytest (backend + monitor)
│       └── deploy.yml                # CD: after Tests pass on main → deploy to Railway
├── docs/
│   ├── PRD.md                            # Product Requirements Document (Traditional Chinese) — keep in sync with implementation
│   ├── ARCHITECTURE.md                   # Technical Architecture Document — system design, ADRs, data flow
│   └── PROJECT_STATUS.md                 # Project management tracker — milestones, checklists, backlog
├── CHANGELOG.md                          # Version history (Keep a Changelog format)
```

## Architecture

### Service Architecture

```
┌─────────────┐     rewrites /api/*     ┌──────────────┐
│  frontend   │ ──────────────────────► │   backend    │
│ Next.js     │                         │  FastAPI     │
│ :3000       │                         │  :8000       │
└─────────────┘                         └──┬───────┬───┘
                                           │       │
                                    ┌──────▼──┐ ┌──▼──────┐
                                    │   db    │ │  redis   │
                                    │ PG:16   │ │ Redis:7  │
                                    │ :5432   │ │ :6379    │
                                    └──▲──────┘ └──▲──────┘
                                       │          │
                                    ┌──┴──────────┴──┐
                                    │    monitor     │
                                    │  APScheduler   │
                                    │  (no port)     │
                                    └────────────────┘
```

### Multi-Agent AI System (Coordinator Pattern)

```
CoordinatorAgent (orchestrator — dispatches to specialists, supports parallel execution)
  ├── SearchAgent        — flight/hotel search, gateway hubs, multi-segment, foreigner discounts
  ├── PriceAgent         — cross-source price comparison, history
  ├── RecommendationAgent — airline ratings (Skytrax), quality scoring, reviews
  ├── ItineraryAgent     — day-by-day planning, nearest-neighbor TSP route optimization
  └── BudgetAgent        — per-country daily cost estimates (TWD), budget breakdowns
```

All agents inherit `BaseAgent` (ABC) which implements the Anthropic tool-use agentic loop:
1. Send messages + tools to Claude API
2. If `stop_reason == "tool_use"` → execute tool locally → feed result back
3. Repeat until `stop_reason == "end_turn"` or max 10 turns

### Database Models (12 tables, PostgreSQL)

`User` → `UserPreference` (1:1), `Trip` (1:N), `ChatSession` (1:N), `Subscription` (1:N), `SubscriptionEmail` (1:N)
`Trip` → `Flight` (1:N), `Hotel` (1:N), `Activity` (1:N), `Itinerary` (1:N)
`Subscription` → `NotificationLog` (1:N)
`PriceHistory` (standalone — no FK)

All IDs are UUIDs. JSONB columns for flexible data (`raw_data`, `metadata`, `schedule`, `messages`, `config`). PostgreSQL ARRAY columns for preferences.

### API Endpoints (`/api/v1/`)

| Group | Endpoints | Auth |
|---|---|---|
| Health | `GET /health` | None |
| Geo | `GET /geo/currency` (IP-based currency detection) | None |
| Auth | `GET /auth/google`, `GET /auth/google/callback`, `POST /auth/refresh`, `GET /auth/me`, `PATCH /auth/me/tier`, `POST /auth/logout` | Mixed |
| Search | `POST /search/flights`, `POST /search/hotels`, `POST /search/direct` (Premium), `POST /search/adventure` | JWT |
| Compare | `POST /compare/flights`, `POST /compare/hotels` | JWT |
| Trips | `GET /`, `POST /`, `GET /{id}`, `PATCH /{id}`, `DELETE /{id}` | JWT |
| Itineraries | `POST /` | JWT |
| Chat | `POST /` (SSE stream: `status`, `text`, `done` events; pass `session_id` to continue), `GET /{session_id}` (restore after reload) | JWT |
| Subscriptions | CRUD + `POST /emails`, `GET /emails`, `DELETE /emails/{id}`, `GET /emails/verify`, `GET /unsubscribe` | JWT (verify/unsub are token-based) |
| Users | `GET /preferences`, `PATCH /preferences` | JWT |

### Data Sources (since 0.7.0)

Two RapidAPI sources, queried in parallel (`asyncio.gather(..., return_exceptions=True)`); a failing source is skipped:
- **Google Flights** (`google-flights-data`): primary flight source
- **Kiwi** (`flights-scraper-real-time`): second flight source, plus hotels and deals
  - Hotels: `geocode()` via `/flights/auto-complete` (Redis 7 days), then `/stays/search/by-coordinates` (`/stays/autocomplete` returns 500)
  - Adventure search and the monitor deal digest: `/deals/search`
- Amadeus (Self-Service shut down 2026-07-17) and Skyscanner (hotels return 410) were removed
- **Quotas are tiny**: Google Flights 110 and Kiwi 120 requests/month. Tests must mock every external call

### Currency

- Google Flights and Kiwi return prices in the requested currency (TWD), so flight search does no conversion
- `app/lib/currency.py`: exchange rates from `open.er-api.com` (no API key), cached in Redis for 6 hours
- `app/api/v1/geo.py`: detects user's currency from IP via `ip-api.com`, cached in Redis for 24 hours

### Authentication Flow

Google OAuth 2.0 (Authlib) → JWT (python-jose, HS256)
- Access token: 30 min TTL
- Refresh token: 7 day TTL
- Two tiers: `BASIC` (default) / `PREMIUM` (gates direct flight search)
- `PATCH /auth/me/tier` for dev/test tier switching (`ALLOW_TIER_SWITCH=true`)

## Development

### Common Commands

```bash
# Start dev environment (hot-reload enabled)
docker compose up --build

# Restart a single service after .env changes
docker compose restart backend

# Stop all services
docker compose down

# Stop and destroy volumes (full reset)
docker compose down -v
```

### Running Tests

```bash
# Simplest: run inside the dev containers (code is bind-mounted, db/redis resolve directly)
docker compose exec backend python -m pytest tests -q
docker compose exec monitor python -m pytest tests -q

# Backend tests (requires PostgreSQL running)
cd backend
uv pip install --system ".[dev]"
pytest --cov=app --cov-report=term-missing

# Monitor tests
cd monitor
uv pip install --system ".[dev]"
pytest --cov=app --cov-report=term-missing

# Frontend tests
cd frontend
npm test                # vitest (unit tests, watch mode)
npm run test:e2e        # playwright (91 tests, API mocked; uses the dev server on :3000)
```

Test environment variables:
```
DATABASE_URL=postgresql+asyncpg://travelai:travelai_dev_password@localhost:5433/travelai_test
REDIS_URL=redis://localhost:6379/0
ENV=test
SECRET_KEY=test-secret-key
```

### Linting & Type Checking

```bash
# Backend (ruff: line-length=100, rules=E,F,I,N,W,UP)
cd backend
ruff check .            # lint
ruff check . --fix      # auto-fix
ruff format .           # format
mypy app/               # type check

# Monitor
cd monitor
ruff check .
ruff format .

# Frontend
cd frontend
npm run lint            # ESLint via Next.js
```

### Database Migrations (Alembic)

```bash
cd backend
alembic upgrade head                              # apply all migrations
alembic revision --autogenerate -m "description"  # create new migration
alembic downgrade -1                              # rollback one step
alembic current                                   # show current revision
```

Note: the DB URL comes from `DATABASE_URL` (set in `alembic/env.py`); `alembic.ini` has none.

### Docker Build Targets

Each Dockerfile has multi-stage builds:

| Service | Development | Production |
|---|---|---|
| backend | `uvicorn --reload` | `uvicorn --workers 4` |
| frontend | `npm run dev` (Next.js dev server) | `npm start` (production build) |
| monitor | `python -m app.main` | `python -m app.main` |

## Deployment

### Tailscale self-hosting (current)

`./scripts/tailscale-up.sh` runs the production images on this machine and shares them on the tailnet (HTTPS port 8443); `down` stops sharing. It replaces the dev containers and uses the same database. Run it again after code changes. Production images have no pytest or hot reload: go back to dev with `docker compose up -d --build`. The user's machine also serves another app on port 443: do not touch it.

Backups: `./scripts/backup-db.sh` (daily systemd user timer, `~/backups/travel-ai`), `./scripts/restore-db.sh <file>`, tests in `scripts/tests/backup-test.sh`.

### Railway (on hold)

Each service has a `railway.toml` with Dockerfile builder. CI/CD via GitHub Actions:
- `test.yml`: runs on all pushes/PRs — lint + type-check + pytest with PostgreSQL service container, Vitest, Playwright E2E, production smoke test
- `deploy.yml`: runs after the Tests workflow succeeds on a push to `main` (or manually via `workflow_dispatch`), then deploys backend/frontend/monitor in parallel. Deploy jobs are skipped while `RAILWAY_TOKEN` is not set

Required GitHub secret: `RAILWAY_TOKEN`

Migrations run before each deploy (`preDeployCommand`). Production refuses to start with the public default `SECRET_KEY`/`JWT_SECRET_KEY`. After changing Dockerfiles, `docker-compose.prod.yml` or settings, run `./scripts/smoke-prod.sh`. Regenerate `frontend/package-lock.json` with npm 10 (`npx npm@10 install`): npm 11 writes a lock that `npm ci` rejects in the Node 22 image.

Railway environment variables to set: see `docs/PRD.md` or `.env.example`.

### VM with Caddy (Alternative)

```bash
docker compose -f docker-compose.prod.yml up -d
```

Requires a `Caddyfile` at project root (not yet created) for TLS termination.

## Environment Variables

See `.env.example` for the complete list. Key groups:

| Group | Variables |
|---|---|
| App | `ENV`, `DEBUG`, `SECRET_KEY`, `FRONTEND_URL`, `BACKEND_URL`, `ALLOW_TIER_SWITCH` |
| Database | `POSTGRES_*`, `DATABASE_URL` |
| Redis | `REDIS_HOST`, `REDIS_PORT`, `REDIS_URL` |
| Google OAuth | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` |
| JWT | `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS` |
| Admin | `ADMIN_ENABLED`, `ADMIN_USERNAME`, `ADMIN_PASSWORD` |
| AI | `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` |
| RapidAPI | `RAPIDAPI_KEY` (Google Flights + Kiwi), `RAPIDAPI_KIWI_HOST`, `RAPIDAPI_GOOGLE_FLIGHTS_HOST` |
| Email | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM`, `EMAIL_FROM_NAME` |
| Frontend (prod) | `NEXT_PUBLIC_API_URL` (not set in dev — uses Docker DNS fallback) |

## Technology Stack

### Backend
| Technology | Version | Purpose |
|---|---|---|
| Python | >=3.12 | Runtime |
| FastAPI | >=0.115.0 | Web framework |
| SQLAlchemy | >=2.0.0 (async) | ORM |
| asyncpg | >=0.30.0 | PostgreSQL driver |
| Alembic | >=1.14.0 | Migrations |
| Anthropic SDK | >=0.42.0 | Claude API |
| Authlib | >=1.4.0 | OAuth2 |
| python-jose | >=3.3.0 | JWT |
| FastAPI-Mail | >=1.4.0 | Email |
| APScheduler | >=3.10.0 | Task scheduling |
| uv | latest | Package manager |
| Ruff | >=0.8.0 | Lint + format |
| mypy | >=1.13.0 | Type checking |

### Frontend
| Technology | Version | Purpose |
|---|---|---|
| Next.js | ^15.1.0 | React framework |
| React | ^19.0.0 | UI |
| Zustand | ^5.0.0 | State management |
| Tailwind CSS | ^4.0.0 | Styling |
| TypeScript | ^5.7.0 | Types |
| Vitest | ^2.1.0 | Testing |
| Playwright | ^1.49.0 | E2E testing |

### Infrastructure
| Technology | Version | Purpose |
|---|---|---|
| PostgreSQL | 16-alpine | Database |
| Redis | 7-alpine | Cache / sessions |
| Docker | multi-stage | Containerization |

## Development Guidelines

### Pre-Flight Check for Git Workflows

Before creating any branch, PR, or running `/bug`:

1. Run `git status` — check for uncommitted changes
2. If the fix/branch depends on uncommitted work, **commit and push that work to main first**
3. Only then create the feature/fix branch from the updated main

**Why**: Creating a fix branch while its parent feature is uncommitted causes CI failures, forces cherry-picks, and breaks the PR workflow. Commit the dependency first, branch second.

### Commit Convention

All commits MUST follow **Conventional Commits** with **sign-off** (`git commit -s`):

```
<type>(<scope>): <description>

Signed-off-by: Name <email>
```

**Types**: `feat`, `fix`, `docs`, `style`, `refactor`, `test`, `chore`

Rules:
- Subject line under 72 characters
- Imperative mood ("add", not "added")
- One logical change per commit
- Always sign off with `-s`

See `.github/COMMIT_CONVENTION.md` for full details.

### Versioning

`MAJOR.MINOR.PATCH`:

- **PATCH** (0.3.0 → 0.3.1): bug fixes, test additions, doc-only changes
- **MINOR** (0.3.x → 0.4.0): new features, API changes, milestone completion
- **MAJOR** (0.x.x → 1.0.0): owner-decided only — never bump major autonomously

### Post-Push CI Check

After every `git push`, **automatically check GitHub Actions CI status**:

```bash
gh run list --limit 1          # Check if run started
gh run watch <run-id> --exit-status  # Watch until completion
```

Report the result to the user. If CI fails, diagnose and offer to fix before moving on.

### Documentation as Source of Truth (`docs/`)

The `docs/` directory contains the project's authoritative design and management documents. **All commands, agents, and workflows MUST stay in sync with these docs.**

| Document | Purpose | Update Trigger |
|---|---|---|
| `docs/PRD.md` | Product Requirements Document (Traditional Chinese) — features, roadmap, acceptance criteria | Entering/leaving plan mode, new feature, requirement change |
| `docs/ARCHITECTURE.md` | Technical Architecture Document — system design, ADRs, data flow | Architectural change, new service/component, technology decision |
| `docs/PROJECT_STATUS.md` | Project management tracker — milestones, checklists, backlog, known issues | Feature completed, bug fixed, milestone reached, status change |

#### Sync Rules

1. **Plan mode entry** — Before designing, read all `docs/*.md` to understand current state. Reference them in the plan.
2. **Plan mode exit** — After the plan is finalized and approved, update the relevant `docs/*.md` files **before** starting implementation:
   - `docs/PRD.md`: new/changed requirements, roadmap updates
   - `docs/ARCHITECTURE.md`: architectural decisions, new components
   - `docs/PROJECT_STATUS.md`: move backlog items to in-progress, add new checklist items
3. **After implementation** — Update `docs/PROJECT_STATUS.md` checklists (mark items complete, update known issues, add to release history). **Always recount** all `- [x]` and `- [ ]` items across the entire file to recalculate category totals and the Overall Progress section (progress bar, percentage, done/total counts) — never do incremental math on stale numbers. When adding a release to `PROJECT_STATUS.md §10`, also add the corresponding entry to `CHANGELOG.md` (Keep a Changelog format).
4. **Commands** — All `.claude/commands/*.md` that reference design docs MUST use `docs/` paths and instruct reading them during triage/planning steps.
5. **Agents** — All `.claude/agents/*.md` MUST be aware of the `docs/` directory and consult relevant docs when making architectural or product decisions.
6. **`/custom-init` refresh** — When refreshing `CLAUDE.md`, the flow MUST read all `docs/*.md` files and ensure CLAUDE.md accurately reflects their content (project structure, known issues, milestone status, architecture overview).

#### Principle: Docs ↔ Code Consistency

The `docs/` directory and codebase must always tell the same story. If they diverge, the docs are stale and must be updated. Never treat docs as static specs — they are living documents that evolve with every feature and fix.

### Checkpoint Validation

**IMPORTANT**: After completing every feature or bug fix, perform a checkpoint validation before considering the task done. Verify that ALL of the following are consistent with each other:

1. **Code** — the actual implementation matches the intended design
2. **Design docs** — `docs/PRD.md` and `docs/ARCHITECTURE.md` are updated to reflect the changes
3. **Project status** — `docs/PROJECT_STATUS.md` checklists updated (items checked, known issues resolved, backlog adjusted)
4. **Tests** — unit tests cover the new/changed code and all tests pass (`uv run pytest tests/ -x -q`)
5. **Lint** — no lint errors in changed files (`uv run ruff check --no-cache <changed paths>`)

If any of these are out of sync, fix them before reporting the task as complete. Do not skip this step.

## Token Efficiency Strategy

The user has a **daily usage quota** and **weekly token limit** on Claude Code. Every interaction consumes tokens. Optimize aggressively to maximize value per token spent.

### Efficiency Algorithm

Before each action, evaluate using this cost-benefit framework:

```
Priority Score = (Impact × Urgency) / Estimated Token Cost

Where:
  Impact   = 1 (trivial) to 5 (critical feature / blocking bug)
  Urgency  = 1 (nice-to-have) to 5 (blocking progress)
  Token Cost = 1 (single edit) to 5 (broad exploration + multi-file changes)
```

**Rules**:
- **Score >= 2.0** → Proceed immediately
- **Score 1.0–1.9** → Proceed, but use minimal-cost approach
- **Score < 1.0** → Defer or ask user if this is worth the token spend

### Token-Saving Practices

1. **Read before exploring** — Use targeted `Glob`/`Grep` with specific patterns instead of broad `Agent` exploration. Only escalate to Agent when directed search fails.
2. **Batch parallel operations** — When multiple independent edits/reads are needed, always combine them into a single parallel tool call.
3. **Minimal diffs** — Use `Edit` (not `Write`) for existing files. Only touch lines that need changing.
4. **Skip unnecessary verification** — If you just wrote a 1-line fix and are confident it's correct, don't re-read the entire file to verify. Trust the Edit tool's output.
5. **Concise responses** — Keep explanations short. The user prefers results over verbose commentary.
6. **Reuse context** — Don't re-read files already read in this session unless they've been modified.
7. **Defer low-priority work** — If the user is near their weekly limit (>80%), proactively flag it and suggest deferring non-critical tasks. Prioritize high-impact items only.
8. **Plan mode for complex tasks** — Enter plan mode for multi-file features to align on approach before spending tokens on implementation. A rejected implementation costs far more than a rejected plan.
9. **Subagent sparingly** — Use `Agent` tool only when the task genuinely requires deep exploration or parallel workstreams. For single-file questions, read the file directly.
10. **One-shot fixes** — For bugs, aim to fix in a single edit cycle: read → identify → fix → verify. Avoid iterative guess-and-check loops.

### Weekly Budget Awareness

When the user reports their token usage level, adjust behavior:

| Usage Level | Strategy |
|---|---|
| **< 50%** | Normal operations. Full features, thorough testing, exploratory work OK. |
| **50–70%** | Efficient mode. Combine tasks, skip non-essential exploration, shorter responses. |
| **70–85%** | Conservation mode. Focus only on high-priority tasks. Suggest deferring medium/low priority items. Minimize Agent tool usage. |
| **> 85%** | Critical mode. Only handle blocking bugs and essential fixes. Ask before any broad exploration. Suggest resuming non-urgent work after token reset. |

**Proactive check**: If the user mentions token usage (e.g., "91% weekly"), immediately acknowledge and adjust strategy for the remainder of the session.

## Known Issues & Incomplete Areas

- **RapidAPI quotas**: Google Flights 110 and Kiwi 120 requests/month on the free plans. Each searched route costs 2 requests, so monitor scans must stay sparse. 429s back off for 1 hour. Backend caches identical GETs in Redis for `RAPIDAPI_CACHE_TTL` (30 min); tests set it to 0. When the quota is used up, searches return 503 `code: quota_exceeded` (localized `detail`) instead of empty results
- **Hotel search**: Kiwi only (geocode, then search by coordinates). `booking_url` links the hotel on Booking.com by its id (Kiwi stays ids are Booking.com hotel ids)
- **Roundtrip results**: Kiwi results include return legs; Google Flights results are outbound only (its return legs cost one extra request per flight)
- **Kiwi flight search**: Sometimes returns 0 itineraries for routes that returned results earlier; empty answers are not cached. Kiwi `stops=0` means direct only (client default is 2)
- **Price history**: `PriceAgent._get_price_history()` wired to price_history table with trend analysis
- **Recommendation preferences**: `RecommendationAgent._get_user_preferences()` wired to user_preferences table
- **Admin panel**: `/admin` is off by default; set `ADMIN_ENABLED=true` and `ADMIN_PASSWORD` in `.env` to use it
- **Schema drift**: five columns are NOT NULL in the models but nullable in the database (KI-15)
- **Caddyfile**: Referenced in `docker-compose.prod.yml` but not created
