# Travel-AI Project Status Tracker

| Field         | Value                                  |
|---------------|----------------------------------------|
| **Product**   | Travel-AI                              |
| **Version**   | 0.9.1                                  |
| **Date**      | 2026-12-27                             |
| **Owner**     | Woodrow Shen (woodrow.shen@gmail.com)  |
| **Status**    | Active Development                     |

> **Purpose**: Single source of truth for project progress, feature completion, and outstanding work items. Updated after each milestone.

---

## Overall Progress

```
Features       ██████████████████████  100% (97/97 items)
Infrastructure ██████████████████░░░░  86%  (18/21 items)
Quality        ██████████████████████  100% (31/31 items)
Documentation  ████████████████░░░░░░  73%  (8/11 items)
─────────────────────────────────────────────
OVERALL        █████████████████████░  96%  (154/160 items)
```

| Category | Done | Total | Remaining | Blocked |
|----------|------|-------|-----------|---------|
| Features (§3) | 97 | 97 | 0 | 0 |
| Infrastructure (§4) | 18 | 21 | 3 | 0 |
| Quality Assurance (§5) | 31 | 31 | 0 | 0 |
| Documentation (§6) | 8 | 11 | 3 | 1 |
| **Total** | **154** | **160** | **6** | **1** |

**Top blockers**: None — all remaining items are unblocked and ready for development.

**Next priorities**: Copy backups to a second device (they are on the same disk as the database).

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Milestone Overview](#2-milestone-overview)
3. [Feature Completion Checklist](#3-feature-completion-checklist)
4. [Infrastructure & DevOps Checklist](#4-infrastructure--devops-checklist)
5. [Quality Assurance Checklist](#5-quality-assurance-checklist)
6. [Documentation Checklist](#6-documentation-checklist)
7. [Known Issues & Technical Debt](#7-known-issues--technical-debt)
8. [Bug Fixes](#8-bug-fixes)
9. [Upcoming Work (Prioritized Backlog)](#9-upcoming-work-prioritized-backlog)
10. [Release History](#10-release-history)

---

## 1. Executive Summary

Travel-AI is an intelligent travel aggregation platform targeting Taiwanese travelers. The core platform (multi-agent AI, flight + hotel search, price monitoring, subscription alerts) is **feature-complete for MVP**. Current focus is on hardening test coverage and production readiness.

| Metric                  | Value      |
|-------------------------|------------|
| Backend test count      | 214        |
| Monitor test count      | 47         |
| Frontend test count     | 184        |
| E2E test count          | 91         |
| Total API endpoints     | 25+        |
| Database tables         | 12         |
| AI agents               | 6 (1 coordinator + 5 specialists) |
| External data sources   | 2 (Google Flights, Kiwi) — Amadeus and Skyscanner removed in 0.7.0 |
| Docker services         | 5          |

---

## 2. Milestone Overview

| Phase | Name                                | Status           | Completion |
|-------|-------------------------------------|------------------|------------|
| 1     | Foundation & Infrastructure         | **Complete**     | 100%       |
| 2     | AI Agent System                     | **Complete**     | 100%       |
| 3     | External API Integration            | **Complete**     | 100%       |
| 4     | Multi-Source Service Layer + Frontend | **Complete**   | 100%       |
| 5     | Price Monitoring Daemon             | **Complete**     | 100%       |
| 6     | Test Coverage                       | **Complete**     | 100%       |
| 7     | Upcoming Features                   | **Planned**      | 0%         |

---

## 3. Feature Completion Checklist

### 3.1 Authentication & User Management

- [x] Google OAuth 2.0 login (Authlib)
- [x] JWT access token (30 min) + refresh token (7 days)
- [x] User tiers: Basic / Premium
- [x] Dev tier switch API (`PATCH /auth/me/tier`)
- [x] User preferences CRUD (`GET/PATCH /preferences`)
- [x] User preferences settings page (`/settings/preferences`)
- [x] User dropdown menu (Subscriptions, Preferences, Sign out)

### 3.2 Flight Search

- [x] Google Flights flight search — primary source (one-way, roundtrip)
- [x] Kiwi flight search — second source (one-way, return)
- [x] Amadeus and Skyscanner removed (Amadeus Self-Service shut down 2026-07-17; Skyscanner hotels return 410)
- [x] `max_stops` filter applied to every source after normalization
- [x] Multi-source parallel search with unified normalizer
- [x] Search results deduplication
- [x] Redis caching for search results
- [x] Direct mode — best non-stop flights from Google Flights + Kiwi (Premium)
- [x] Adventure mode — cheapest destinations from origin via Kiwi deals
- [x] Currency auto-detection (IP-based); flight and hotel sources return TWD directly
- [x] Search form state persistence (localStorage)

### 3.3 Flight Comparison

- [x] Cross-source price comparison endpoint (`POST /compare/flights`)
- [x] Floating comparison bar in frontend
- [x] Dark mode badges for source labels
- [x] Roundtrip compare label
- [x] 429 backoff handling for RapidAPI

### 3.4 Hotel Search

- [x] SearchService hotel method (Kiwi: geocode via flights auto-complete, then search by coordinates)
- [x] PriceService hotel method (cache-based comparison)
- [x] Hotel comparison endpoint (`POST /compare/hotels`)
- [x] Frontend hotel search page (form + results)
- [x] Frontend hotel comparison

### 3.5 AI Chat System

- [x] CoordinatorAgent (orchestrator with parallel dispatch)
- [x] SearchAgent — flight/hotel search, gateway hubs, multi-segment
- [x] PriceAgent — cross-source comparison
- [x] RecommendationAgent — airline ratings, quality scoring
- [x] ItineraryAgent — day-by-day planning, TSP route optimization
- [x] BudgetAgent — per-country daily cost estimates (TWD)
- [x] SSE streaming chat endpoint
- [x] Multi-turn conversation support
- [x] Agent layer integrated with multi-source search (Google Flights + Kiwi)
- [x] PriceAgent wired to price_history DB (trend analysis: increasing/decreasing/stable)
- [x] RecommendationAgent wired to user preferences DB

### 3.6 Trip Management

- [x] Trip CRUD (create, read, update, delete)
- [x] Flight / Hotel / Activity / Itinerary associations
- [x] Trip detail page in frontend
- [x] Itinerary generation endpoint

### 3.7 Subscription & Notification System

- [x] Subscription CRUD endpoints
- [x] Email registration with verification flow
- [x] Email list & delete endpoints (`GET/DELETE /subscriptions/emails`)
- [x] Unsubscribe via token
- [x] Subscription management page (`/settings/subscriptions`)
- [x] Add/delete emails in UI
- [x] Create/toggle/delete subscriptions in UI
- [x] Verification status display

### 3.8 Price Monitoring Daemon

- [x] APScheduler with 3 jobs (price_scan, deal_digest, cleanup)
- [x] Bug Fare anomaly detection algorithm
- [x] price_scan — Kiwi + Google Flights search → price_history → anomaly detect → notify
- [x] deal_digest — price_history + Kiwi deals → user preference filter → email
- [x] cleanup — price_history 180d + notification_log 90d purge
- [x] Notifier — email dispatch with trigger conditions + cooldown
- [x] Route filtering + user preference filtering
- [x] Multi-source monitoring with cross-source bug fare validation (Kiwi vs Google Flights)
- [x] Price-drop alerts on the RapidAPI path (one check per route, cheapest fare across sources)
- [x] Fixed departure date scan (uses subscription config departure_date, not now+14d)
- [x] Roundtrip support for all monitor clients (Kiwi, Google Flights)
- [x] Bug Fare/Deal Digest default to roundtrip; Price Drop supports oneway/roundtrip
- [x] Subscription config validation (departure_date, return_date, trip_type, date_flexibility)
- [x] Expired subscription auto-deactivation (departure_date < today in cleanup task)
- [x] Price history API supports departure_date and return_date query filters
- [x] Frontend subscription form: date pickers, trip type selector, date flexibility selector
- [x] RouteSelector and PriceTrendChart display departure/return date info
- [x] i18n keys for new subscription fields (all 12 locales)

### 3.9 Frontend Pages

- [x] Landing page
- [x] Search page
- [x] Compare page
- [x] Trip page
- [x] Chat page
- [x] Auth callback page
- [x] Settings — Subscriptions (`/settings/subscriptions`)
- [x] Settings — Preferences (`/settings/preferences`)
- [x] Monitor — Price monitoring dashboard (`/monitor`)

### 3.10 Frontend State Management

- [x] Auth store + useAuth hook
- [x] Search store + useSearch hook
- [x] Chat store + useChat hook (SSE; session id kept in localStorage, messages restored after reload)
- [x] Trip store + useTrip hook
- [x] Compare store + useCompare hook
- [x] Subscription store + useSubscription hook
- [x] Preferences store + usePreferences hook
- [x] Monitor store + useMonitor hook

### 3.11 Internationalization (i18n)

- [x] Frontend: next-intl integration with `[locale]` App Router routing
- [x] Frontend: Translation message files (zh-TW + en, ~200 keys each)
- [x] Frontend: All pages and components use `useTranslations()` (no hardcoded strings)
- [x] Frontend: LanguageSwitcher component in Header and Preferences page
- [x] Frontend: next-intl middleware with API route bypass
- [x] Backend: `preferred_language` column in user_preferences + Alembic migration
- [x] Backend: Locale detection middleware (Accept-Language header → `request.state.locale`)
- [x] Backend: `t(key, locale)` translation function with dotted key support + fallback
- [x] Backend: Localized error messages (zh-TW + en, ~30 keys)
- [x] Backend: AI agent locale-aware system prompts (6 agents)
- [x] Backend: Email templates localized (4 templates × 2 languages = 8 files)

---

## 4. Infrastructure & DevOps Checklist

### 4.1 Containerization

- [x] Backend Dockerfile (multi-stage: base → dev → prod)
- [x] Frontend Dockerfile (multi-stage: base → dev → builder → prod)
- [x] Monitor Dockerfile (multi-stage: base → dev → prod)
- [x] docker-compose.yml (5 services)
- [x] docker-compose.override.yml (dev: hot-reload, volume mounts)
- [x] docker-compose.prod.yml (Caddy proxy, no volumes)
- [ ] Caddyfile for TLS termination (referenced but not created)

### 4.2 Admin & Operations

- [x] SQLAdmin database browser (`/admin`, off by default; `ADMIN_ENABLED=true` also needs `ADMIN_PASSWORD`, login required)

### 4.3 CI/CD

- [x] GitHub Actions `test.yml` — lint + type-check + pytest (backend + monitor)
- [x] GitHub Actions `deploy.yml` — after Tests pass on main → deploy to Railway (parallel)
- [x] PostgreSQL service container in CI
- [x] Frontend lint/type-check in CI (ESLint + TypeScript `--noEmit`)
- [x] Frontend unit tests in CI (Vitest)
- [x] Redis service container in CI (redis:7-alpine for backend + monitor)
- [x] E2E tests and production smoke test in CI (`scripts/smoke-prod.sh`)

### 4.4 Deployment

- [x] Self-hosting over Tailscale (`scripts/tailscale-up.sh`)
- [x] Railway configuration (`railway.toml` per service)
- [x] Environment variable documentation (`.env.example`)
- [ ] Production deployment verified end-to-end
- [ ] Monitoring / alerting setup (Grafana, Sentry, etc.)
- [x] Backup strategy for PostgreSQL (daily, verified, 30 kept; `scripts/backup-db.sh`, `scripts/restore-db.sh`)

---

## 5. Quality Assurance Checklist

### 5.1 Backend Tests (214 passing)

- [x] Model tests (SQLAlchemy ORM)
- [x] Auth API tests (Google OAuth, JWT, tiers)
- [x] Agent tests (BaseAgent, Coordinator, specialists)
- [x] Service tests (search, compare, subscription, email)
- [x] Client tests (Kiwi, Google Flights; Kiwi fixtures captured from real responses)
- [x] Normalizer tests (multi-source → unified format)
- [x] Currency conversion tests

### 5.2 Monitor Tests (47 passing)

- [x] Anomaly detector tests
- [x] Client tests (RapidAPI base, Kiwi, Google Flights)
- [x] Rate limiter tests
- [x] Normalizer tests (Kiwi + Google Flights price extraction)

### 5.3 Frontend Tests (184 passing)

- [x] Auth store tests (Vitest)
- [x] Compare store tests (Vitest)
- [x] Subscription store tests (Vitest — 18 tests: CRUD, error handling, cascade delete)
- [x] Preferences store tests (Vitest — 8 tests: fetch, update, error paths)
- [x] Search store tests (Vitest — 17 tests: params, results, sorting, reset)
- [x] Component tests (Button, Input, Card, FlightCard, HotelCard, Footer, Header, SearchForm, CompareTable — 89 tests)
- [x] Hook tests (useCompare, useTrip — 14 tests)

### 5.4 End-to-End Tests (91 passing, run in CI)

- [x] Auth flow — sign in, user name, logout, protected pages, navigation, user menu, mobile menu (11 tests)
- [x] Auth callback — success, error params, no token, return-to-home (4 tests)
- [x] Search → Results → Compare flow — flight/hotel search, one-way/roundtrip, sort, compare bar, error/empty states (22 tests)
- [x] Compare page — manual compare, loading, error, type switching, price highlighting (10 tests)
- [x] Trip management — CRUD, status badges, itinerary view, confirm dialogs, empty/error states (14 tests)
- [x] Settings — subscription CRUD, email add/remove, toggle, preferences save/load, complete flow (19 tests)
- [x] Chat conversation flow — streamed answer, session continued, restored after reload, New chat, header link (3 tests)
- [x] Price monitor page — route selector, trend chart, subscriptions, notifications (13 tests)

### 5.5 Code Quality

- [x] Backend linting (Ruff: E, F, I, N, W, UP)
- [x] Backend type checking (mypy)
- [x] Monitor linting (Ruff)
- [x] Frontend linting (ESLint via Next.js)
- [x] Frontend type checking (TypeScript strict)

---

## 6. Documentation Checklist

- [x] `CLAUDE.md` — Development guide and AI assistant instructions
- [x] `docs/PRD.md` — Product Requirements Document (Traditional Chinese)
- [x] `docs/ARCHITECTURE.md` — Technical Architecture Document with ADRs
- [x] `docs/PROJECT_STATUS.md` — This file (project management tracker)
- [x] `CHANGELOG.md` — Version history (Keep a Changelog format)
- [x] `README.md` — Quick start and overview
- [x] `.env.example` — Environment variable reference
- [x] `.github/COMMIT_CONVENTION.md` — Commit message standards
- [ ] API documentation (auto-generated Swagger at `/docs` — verify completeness)
- [ ] Deployment runbook (step-by-step production deployment guide)
- [ ] Incident response playbook

---

## 7. Known Issues & Technical Debt

| ID | Severity | Area | Description | Status |
|----|----------|------|-------------|--------|
| KI-01 | Medium | Backend | Hotel search methods are stubs returning empty results | Fixed — Kiwi hotel search by coordinates (0.7.0) |
| KI-02 | Medium | Backend | `PriceAgent._get_price_history()` not wired to DB | Fixed |
| KI-03 | Medium | Backend | `RecommendationAgent._get_user_preferences()` not querying DB | Fixed |
| KI-05 | Low | Infra | Caddyfile for production TLS not created (Railway 不需要) | Open |
| KI-07 | Low | External | RapidAPI free tier rate limits (429 errors) — backoff implemented | Mitigated |
| KI-10 | Medium | External | RapidAPI free quotas are small: Google Flights 110 and Kiwi 120 requests/month. Each searched route costs 2 requests; monitor scans must stay sparse | Mitigated — identical RapidAPI GETs cached in Redis for 30 min (`RAPIDAPI_CACHE_TTL`), empty results not cached (0.7.1) |
| KI-11 | Low | Backend | Hotels have a single source (Kiwi) and no booking deep link (`booking_url` empty) | Partly fixed — `booking_url` links the hotel on Booking.com by its id, with dates and guests (0.7.2). Still a single hotel source |
| KI-12 | Low | Backend | Roundtrip results show outbound legs only: Google Flights and Kiwi normalizers do not fill `return_segments` | Partly fixed — Kiwi return legs parsed (0.7.1). Google Flights still outbound only: its return legs need one extra request per flight |
| KI-13 | Low | Backend | Kiwi flight search is not passed the user's currency (always TWD) | Fixed (0.7.1) |
| KI-14 | Low | External | Kiwi flight search sometimes returns 0 itineraries for routes that returned results earlier the same day | Mitigated — default was `stops=0` (direct only); now up to 2 stops, and empty answers are never cached (0.7.1). Google Flights also occasionally times out (30 s) and returns nothing for one request |
| KI-08 | Low | Testing | Frontend E2E tests not written (Playwright configured but empty) | Fixed — 91 E2E tests (8 spec files), run in CI since 0.8.2 |
| KI-15 | Low | Backend | Five columns are NOT NULL in the models but nullable in the database (`chat_sessions.messages`, `flights.stops`, `subscription_emails.is_verified`, `subscriptions.config`, `subscriptions.is_active`); found with `alembic check` | Open — needs a migration |
| KI-09 | Low | Infra | `alembic.ini` has hardcoded dev DB URL | Fixed — URL removed; `alembic/env.py` uses `DATABASE_URL` (0.7.1) |

---

## 8. Bug Fixes

| ID | Date | Issue | Description | Fix | PR |
|----|------|-------|-------------|-----|----|
| BF-01 | 2026-03-15 | [#1](https://github.com/woodrow/travel-ai/issues/1) | Subscription tests sent real SMTP emails to `example.com` addresses, causing bounce-back notifications to the project owner | Added `conftest.py` auto-mock for `send_verification_email` in subscription tests + `ENV=test` safety guard in `EmailService.send_email` + DNS/MX deliverability validation via `email-validator` in the add-email endpoint | [#2](https://github.com/woodrow/travel-ai/pull/2) |
| BF-02 | 2026-12-09 | — | Default Claude model `claude-sonnet-4-20250514` retired 2026-06-15; every agent call returned 404 | Default model changed to `claude-sonnet-5-5` | — |
| BF-03 | 2026-12-09 | — | Premium direct search returned 500 and adventure search was always empty: Amadeus Self-Service shut down 2026-07-17 | Removed Amadeus; direct search uses Google Flights + Kiwi with `max_stops=0`, adventure uses Kiwi deals | — |
| BF-04 | 2026-12-09 | — | Hotel search always empty: Skyscanner hotels return 410, Kiwi `/stays/autocomplete` returns 500, Kiwi parser read the wrong keys | Kiwi geocode + `/stays/search/by-coordinates` with corrected params and new normalizer | — |
| BF-05 | 2026-12-09 | — | Price-drop alerts only ran on the Amadeus path, so none were sent after the shutdown | Price-drop check moved to the Kiwi/Google Flights scan path | — |
| BF-06 | 2026-12-09 | — | Google Flights roundtrip results with `bookingToken: null` crashed result conversion (500) | Null booking token coerced to empty string | — |
| BF-07 | 2026-12-09 | — | `max_stops` was only sent to Amadeus, so the filter did nothing for other sources | Filter applied after normalization for all sources | — |
| BF-08 | 2026-12-09 | — | Dev db container lost networking when host port 5432 was taken by another local Postgres | Host port mapped to 5433; test conftest connects to `db` inside containers and `localhost:5433` on the host | — |
| BF-09 | 2026-12-10 | — | Kiwi flight normalizer read the wrong shapes: `bookingOptions` is a dict (booking URL always empty), connecting flights showed the first stop as destination, roundtrip itineraries (`outbound`/`inbound`) produced empty flights | Normalizer rewritten against captured real responses; relative booking URLs made absolute | — |
| BF-10 | 2026-12-10 | — | Monitor `extract_kiwi_price` read `price.raw`/`legs`, which real Kiwi responses do not have, so Kiwi never contributed to price scans | Reads `price.amount` and `sector`/`outbound` segments | — |
| BF-11 | 2026-12-10 | — | `deploy.yml` failed in 0 s on every push since March: it called `test.yml`, which has no `workflow_call` trigger | Deploy now runs via `workflow_run` after Tests succeed on main, and is skipped while `RAILWAY_TOKEN` is unset | — |
| BF-12 | 2026-12-10 | — | When the RapidAPI monthly quota ran out, every search silently returned an empty list, so users saw "no flights/hotels found" | Empty results while a source is backing off after a 429 now raise `QuotaExceededError`: API returns 503 with a localized message, agent tools return it as an error, and the 429 reason is logged | — |
| BF-13 | 2026-12-10 | — | AI chat unusable: `/chat` showed a "coming soon" page and the header link was disabled; the reply arrived only after all agents finished; text events showed raw JSON; history was never saved (SDK objects, duplicated turns) and the frontend never sent `session_id` | Chat page enabled; coordinator reply streamed with agent status events; plain-text history saved after the stream and continued via `session_id`; stored replies marked `[Tools used: ...]` so Claude does not disown earlier real results | — |
| BF-14 | 2026-12-10 | — | Reloading `/chat` lost the conversation: messages and `session_id` lived only in memory and there was no API to read a session back, so the next message started a new conversation | `session_id` kept in localStorage; new `GET /chat/{session_id}` (own sessions only, tools-used marker removed) restores the messages; "New chat" button starts over | — |
| BF-15 | 2026-12-27 | — | `/admin` was on by default, also in production, without any login: anyone could read, edit and delete all user data | Off by default; needs `ADMIN_PASSWORD` and a login | — |
| BF-16 | 2026-12-27 | — | A deployment without `JWT_SECRET_KEY` / `SECRET_KEY` silently used the default published in this repo, so login tokens could be forged; `docker-compose.prod.yml` did not pass `JWT_SECRET_KEY` | Backend and monitor refuse to start with a public default outside development; all variables passed | — |
| BF-17 | 2026-12-27 | — | A first deployment could not work: frontend image failed (`public/` missing), API URL fixed to `http://backend:8000` at build time, no migrations, backend ignored Railway's `PORT`, `postgresql://` URLs picked a sync driver | All fixed; `scripts/smoke-prod.sh` runs the production stack in CI | — |
| BF-18 | 2026-12-27 | — | 25 of 91 E2E tests failed unnoticed since 0.4.0 (locale in URLs, renamed labels, new route keys): CI did not run them, and this file reported the suite as passing | Tests updated; E2E runs in CI against the production build | — |
| BF-19 | 2026-12-27 | — | In production, chat replies arrived all at once: `next start` gzips the proxied SSE stream and holds it until the end | Chat response sends `Cache-Control: no-transform` | — |

---

## 9. Upcoming Work (Prioritized Backlog)

### Priority: Medium — 上線路徑（Launch Path）

| Item | Description | Estimated Effort | Blocked By |
|------|-------------|-----------------|------------|
| Off-machine backup copy | 每日備份與資料庫在同一顆硬碟，需另存一份到其他裝置 | Small | — |

### Priority: Low

| Item | Description | Estimated Effort | Blocked By |
|------|-------------|-----------------|------------|
| Railway deployment | 暫緩：目前用 Tailscale 自架，需要對外公開時再做 | Medium | — |
| Caddyfile | TLS config for VM deployment（僅 VM 部署需要，Railway 不需要） | Small | — |
| Deployment runbook | Step-by-step production deployment documentation | Small | — |
| Incident playbook | Monitoring alerts and response procedures | Small | Production deployment |

### On Hold

(none)

---

## 10. Release History

| Version | Date       | Highlights |
|---------|------------|------------|
| 0.1.0   | 2026-03-03 | Initial release: multi-agent AI, flight search (3 sources), chat, subscriptions, monitoring daemon, CI/CD |
| 0.2.0   | 2026-03-13 | Subscription UI, preferences page, user dropdown, monitor tasks implemented, notifier email sending, docs reorganization |
| 0.3.0   | 2026-03-17 | Hotel search integration (Skyscanner + Kiwi), Google Flights 4th flight source, email bounce fix |
| 0.4.0   | 2026-03-18 | Full-stack i18n: zh-TW + en, next-intl frontend, locale middleware, AI agent localization, email templates |
| 0.5.0   | 2026-03-18 | Price monitoring dashboard: /monitor page with Recharts price trend chart, route selector, subscription overview, notification history; new API endpoints (price-history, notifications) |
| 0.6.1   | 2026-03-20 | SQLAdmin database browser (/admin), fix frontend 500 error (stale .next manifest), roundtrip ↔ arrow display |
| 0.6.0   | 2026-03-20 | Monitor refactoring: fixed departure date + roundtrip support for all clients, subscription config (departure_date, return_date, trip_type, date_flexibility), expired subscription auto-cleanup, price-history date filters, frontend date pickers and trip type UI, i18n updates (12 locales) |
| 0.7.0   | 2026-12-10 | Data sources reduced to Google Flights + Kiwi (Amadeus shut down, Skyscanner dropped); direct, adventure and hotel search fixed; price-drop alerts restored; Claude model updated to claude-sonnet-5-5; dev DB host port 5433 |
| 0.9.1   | 2026-12-27 | Daily verified database backups and a restore script |
| 0.9.0   | 2026-12-27 | Self-hosting over Tailscale with production images; ports closed to the LAN; chat streaming fixed in production |
| 0.8.2   | 2026-12-27 | Launch blockers fixed: `/admin` login and off by default, public default secrets refused, production images build and run, migrations on deploy; Next.js 15.5.31; E2E and production smoke tests in CI |
| 0.8.1   | 2026-12-10 | Chat conversation restored after a page reload (`GET /chat/{session_id}`), "New chat" button |
| 0.8.0   | 2026-12-10 | AI chat enabled: streamed replies with agent progress, conversation memory via session_id, localized chat UI (12 languages) |
| 0.7.4   | 2026-12-10 | Quota exhaustion reported as 503 with a localized message instead of empty results; agents relay it; 429 reason logged |
| 0.7.3   | 2026-12-10 | Deploy workflow fixed: runs after Tests succeed on main, skipped until `RAILWAY_TOKEN` is set |
| 0.7.2   | 2026-12-10 | Hotel results link to the hotel on Booking.com (dates, guests and currency prefilled) |
| 0.7.1   | 2026-12-10 | RapidAPI response cache (30 min), Kiwi gets user currency and allows connections, Kiwi roundtrip return legs, Kiwi normalizer and monitor price extraction fixed for real response shapes, alembic.ini URL removed |

---

*Last updated: 2026-12-27*
