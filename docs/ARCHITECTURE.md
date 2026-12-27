# Travel-AI Technical Architecture Document

| Field       | Value                                  |
|-------------|----------------------------------------|
| **Product** | Travel-AI                              |
| **Version** | 1.0                                    |
| **Date**    | 2026-12-27                             |
| **Owner**   | Woodrow Shen (woodrow.shen@gmail.com)  |
| **License** | MIT                                    |

---

## Table of Contents

1. [System Overview](#system-overview)
2. [Backend Architecture](#backend-architecture)
3. [Frontend Architecture](#frontend-architecture)
4. [Monitor Service Architecture](#monitor-service-architecture)
5. [Authentication and Authorization](#authentication-and-authorization)
6. [Data Flow and Integration](#data-flow-and-integration)
7. [Email and Notification System](#email-and-notification-system)
8. [Infrastructure and Deployment](#infrastructure-and-deployment)
9. [Testing Architecture](#testing-architecture)
10. [Architecture Decision Records](#architecture-decision-records)

---

## System Overview

Travel-AI is an intelligent travel aggregation platform that uses a multi-agent AI system (Anthropic Claude) to search, compare, and recommend flights, hotels, and activities. It provides AI-driven chat, personalized recommendations, itinerary planning, and price monitoring with email alerts.

**Target audience:** Taiwanese travelers (default currency TWD, Asia-Pacific gateway hubs).

### Technology Stack

| Layer          | Technology                                | Version    |
|----------------|-------------------------------------------|------------|
| Backend        | Python, FastAPI, SQLAlchemy (async)       | 3.12, 0.115+ |
| Frontend       | Next.js, React, Zustand, Tailwind CSS, Recharts | 15, 19, 5, 4, 2 |
| Database       | PostgreSQL (asyncpg driver)               | 16         |
| Cache          | Redis                                     | 7          |
| AI             | Anthropic Claude SDK                      | 0.42+      |
| Auth           | Google OAuth 2.0 (Authlib) + JWT (python-jose) | --     |
| Scheduling     | APScheduler                               | 3.10+      |
| Email          | FastAPI-Mail (Jinja2 templates, SMTP)     | 1.4+       |
| Migrations     | Alembic                                   | 1.14+      |
| Package Mgmt   | uv (Python), npm (Node.js)               | latest     |
| Containerization | Docker, Docker Compose                  | multi-stage |

### High-Level Architecture

```
                         ┌─────────────────┐
                         │    Browser /     │
                         │   Mobile Client  │
                         └────────┬────────┘
                                  │
                    ┌─────────────▼─────────────┐
                    │     frontend (Next.js)     │
                    │     :3000                  │
                    │   rewrites /api/* ─────────┼──────┐
                    └───────────────────────────┘      │
                                                       ▼
                                           ┌───────────────────┐
                                           │  backend (FastAPI) │
                                           │  :8000             │
                                           └──┬────────┬───────┘
                                              │        │
                        ┌─────────────────────┤        ├──────────────────┐
                        ▼                     ▼        ▼                  ▼
                ┌──────────────┐    ┌──────────┐  ┌─────────┐   ┌───────────────┐
                │  PostgreSQL  │    │  Redis   │  │ Claude  │   │ External APIs │
                │  :5432       │    │  :6379   │  │   API   │   │ (RapidAPI)    │
                │  (16-alpine) │    │ (7-alpine)│  │         │   │ Google Flts,  │
                └──────▲───────┘    └────▲─────┘  └─────────┘   │ Kiwi          │
                       │                 │                       └───────────────┘
                       │                 │
                ┌──────┴─────────────────┴──────┐
                │     monitor (APScheduler)     │
                │     (no exposed port)         │
                └───────────────────────────────┘
```

**Services:**

| Service    | Role                                                   | Port  |
|------------|--------------------------------------------------------|-------|
| `frontend` | Next.js 15 app; proxies `/api/*` requests to backend   | 3000  |
| `backend`  | FastAPI REST API, AI agent orchestration, business logic | 8000  |
| `db`       | PostgreSQL 16 with JSONB and ARRAY column support       | 5432 (host: 5433) |
| `redis`    | Cache layer for search results, hotel geocodes, exchange rates, sessions | 6379  |
| `monitor`  | Background daemon for price scanning and deal alerts     | none  |

---

## Backend Architecture

### Database Models (11 Tables)

All primary keys are UUIDs. JSONB columns store flexible data (`raw_data`, `metadata`, `schedule`, `messages`, `config`). PostgreSQL ARRAY columns store preference lists.

```
User ──┬── UserPreference  (1:1)
       ├── Trip            (1:N) ──┬── Flight     (1:N)
       ├── ChatSession     (1:N)   ├── Hotel      (1:N)
       ├── Subscription    (1:N)   ├── Activity   (1:N)
       └── SubscriptionEmail (1:N) └── Itinerary  (1:N)

Subscription ── NotificationLog  (1:N)
PriceHistory  (standalone, no FK)
```

**Table details:**

| Table                | Key Fields                                                                 |
|----------------------|----------------------------------------------------------------------------|
| `users`              | id, email, name, avatar_url, google_id, tier (basic/premium), last_login   |
| `user_preferences`   | user_id, preferred_airlines[], excluded_airlines[], preferred_alliances[], cabin_classes[], max_stops, home_airports[] |
| `trips`              | user_id, title, description, destination, start_date, end_date, metadata (JSONB) |
| `flights`            | trip_id, airline, flight_no, origin, destination, departure, arrival, stops, duration_minutes, cabin_class, price_*, source, raw_data (JSONB) |
| `hotels`             | trip_id, name, location, check_in, check_out, stars, rating, price_per_night, source, raw_data (JSONB) |
| `activities`         | trip_id, name, location, description, start_time, end_time, price_*, category, source, raw_data (JSONB) |
| `price_history`      | origin, destination, departure_date, return_date, airline, price_*, source, cabin_class, stops, raw_data (JSONB) |
| `itineraries`        | trip_id, title, description, schedule (JSONB day-by-day breakdown)          |
| `chat_sessions`      | user_id, title, messages[] (JSONB message history)                         |
| `subscriptions`      | user_id, type (bug_fare/price_drop/deal_digest), origin, destination, config (JSONB: origins, destinations, departure_date, return_date, trip_type, date_flexibility, target_price, frequency, airline_override), is_active, last_sent_at |
| `subscription_emails`| user_id, email, verified, subscribed_types[], created_at                   |
| `notification_log`   | Audit trail for sent notifications (linked to Subscription)                |

### API Endpoints

All endpoints are under the `/api/v1/` prefix.

**Health and Geo (no auth)**

| Method | Path             | Description                                      |
|--------|------------------|--------------------------------------------------|
| GET    | `/health`        | Service health check                             |
| GET    | `/geo/currency`  | IP-based currency detection (ip-api.com, cached 24h in Redis) |

**Auth (mixed auth)**

| Method | Path                      | Auth    | Description                              |
|--------|---------------------------|---------|------------------------------------------|
| GET    | `/auth/google`            | None    | Initiate Google OAuth flow               |
| GET    | `/auth/google/callback`   | None    | Google OAuth callback                    |
| POST   | `/auth/refresh`           | None    | Refresh access token                     |
| GET    | `/auth/me`                | JWT     | Get authenticated user profile           |
| PATCH  | `/auth/me/tier`           | JWT     | Switch tier (dev-only, `ALLOW_TIER_SWITCH=true`) |
| POST   | `/auth/logout`            | JWT     | Logout and invalidate session            |

**Search (JWT required)**

| Method | Path                 | Description                                        |
|--------|----------------------|----------------------------------------------------|
| POST   | `/search/flights`    | Multi-source flight search (Google Flights + Kiwi) |
| POST   | `/search/hotels`     | Hotel search (Kiwi, geocode + by-coordinates)      |
| POST   | `/search/direct`     | Direct flights only (Premium tier required); Google Flights + Kiwi with `max_stops=0`, ranked by `_score_direct_flight` |
| POST   | `/search/adventure`  | Inspiration mode search (Kiwi `/deals/search`)     |

**Compare (JWT required)**

| Method | Path               | Description                                          |
|--------|--------------------|------------------------------------------------------|
| POST   | `/compare/flights`  | Multi-source flight comparison                      |
| POST   | `/compare/hotels`   | Hotel comparison                                    |

**Trips (JWT required)**

| Method | Path            | Description        |
|--------|-----------------|--------------------|
| GET    | `/trips`        | List user trips    |
| POST   | `/trips`        | Create trip        |
| GET    | `/trips/{id}`   | Get trip details   |
| PATCH  | `/trips/{id}`   | Update trip        |
| DELETE | `/trips/{id}`   | Delete trip        |

**Itineraries (JWT required)**

| Method | Path             | Description                     |
|--------|------------------|---------------------------------|
| POST   | `/itineraries`   | Generate itinerary from trip    |

**Chat (JWT required)**

| Method | Path      | Description                                          |
|--------|-----------|------------------------------------------------------|
| POST   | `/chat`   | Send message (optional `session_id`); returns SSE stream: `status` `{agents}`, `text` `{content}`, `done` `{session_id}` |
| GET    | `/chat/{session_id}` | Messages of one of the user's sessions (404 otherwise), `[Tools used: ...]` prefix removed; used to restore the chat after a reload |

**Subscriptions (JWT required, except token-based verify/unsubscribe)**

| Method | Path                          | Description                  |
|--------|-------------------------------|------------------------------|
| GET    | `/subscriptions`              | List subscriptions           |
| POST   | `/subscriptions`              | Create subscription          |
| PATCH  | `/subscriptions/{id}`         | Update subscription          |
| DELETE | `/subscriptions/{id}`         | Delete subscription          |
| POST   | `/subscriptions/emails`       | Add subscriber email         |
| GET    | `/subscriptions/emails/verify`| Verify email (token-based)   |
| GET    | `/subscriptions/notifications`| List user's notification logs |
| GET    | `/subscriptions/unsubscribe`  | Unsubscribe (token-based)    |

**Price History (JWT required)**

| Method | Path              | Description                                        |
|--------|-------------------|----------------------------------------------------|
| GET    | `/price-history`  | Price history for subscribed routes (origin, destination, days, departure_date, return_date params) |

**Users (JWT required)**

| Method | Path                  | Description               |
|--------|-----------------------|---------------------------|
| GET    | `/users/preferences`  | Get user travel preferences |
| PATCH  | `/users/preferences`  | Update preferences         |

### Multi-Agent AI System

The AI system follows a coordinator pattern where a central orchestrator dispatches requests to specialist agents. All agents support parallel execution.

```
CoordinatorAgent (orchestrator)
  ├── SearchAgent           — flight/hotel search, gateway hubs, foreigner discounts
  ├── PriceAgent            — cross-source price comparison, history
  ├── RecommendationAgent   — airline ratings (Skytrax), quality scoring
  ├── ItineraryAgent        — day-by-day planning, nearest-neighbor TSP optimization
  └── BudgetAgent           — per-country daily cost estimates (TWD), budget breakdowns
```

**Agent execution loop (BaseAgent):**

All agents inherit from `BaseAgent` (ABC) which implements the Anthropic tool-use agentic loop:

1. Send messages + tool definitions to Claude API.
2. If `stop_reason == "tool_use"`, execute the tool locally, feed the result back.
3. Repeat until `stop_reason == "end_turn"` or max 10 turns.

**CoordinatorAgent** routes user messages to specialist agents, orchestrates multi-agent responses, and maintains chat context across turns.

### Services Layer

| Service               | Responsibility                                                                |
|-----------------------|-------------------------------------------------------------------------------|
| `SearchService`       | Multi-source flight search (Google Flights + Kiwi parallel query via shared `_fetch_normalized_flights()`, used by `search_flights` and `search_direct`), post-normalization `max_stops` filter, deduplication, Redis cache; Kiwi hotel search (geocode + by-coordinates); Kiwi deals for adventure mode |
| `PriceService`        | Multi-source price comparison (Google Flights + Kiwi) + unified compare via Redis cache; Kiwi-only hotel comparison |
| `ChatService`         | Streams the coordinator's reply (`BaseAgent.run_stream`), emits agent status, keeps plain-text history |
| `ItineraryService`    | Schedule generation, optimization                                             |
| `SubscriptionService` | Subscription CRUD, email verification lifecycle                               |
| `EmailService`        | SMTP dispatch, Jinja2 templated notifications                                 |
| `NotificationService` | Alert dispatch routing                                                        |

### External API Clients

Since 0.7.0 the only data sources are Google Flights and Kiwi, both via RapidAPI (see ADR-10). Amadeus and Skyscanner clients were removed.

**RapidAPIBaseClient** (base class)
- Shared `httpx.AsyncClient` instance
- Automatic `x-rapidapi-key` / `x-rapidapi-host` header injection
- HTTP 429 triggers a per-host 1-hour backoff; the 429 body (monthly quota vs. rate limit) is logged
- Quota exhaustion is surfaced, not hidden: when a search comes back empty and a source it used is backing off, `raise_if_quota_exhausted()` raises `QuotaExceededError`. The API returns 503 `{"detail": <localized>, "code": "quota_exceeded"}` with `Retry-After: 3600`; agent tools (`BaseAgent.run_tool`) return the same message as a tool error so Claude can tell the user. Partial results (one source still working) are returned as usual
- Graceful error handling: returns empty dict/list on failure

**GoogleFlightsClient** (extends RapidAPIBaseClient) -- primary flight source
- `search_flights` (one-way and roundtrip), `get_price_graph`, `get_booking_details`

**KiwiClient** (extends RapidAPIBaseClient) -- second flight source, only hotel source, deals
- `search_flights` (one-way and return), `autocomplete`, `price_trends`
- `search_deals` -- `/deals/search` with `query=<origin IATA>`, reads `data.itineraries[]`
- `geocode(query) -> (lat, lng) | None` -- `/flights/auto-complete` city `gps`
- `search_hotels_by_coordinates(...)` -- `/stays/search/by-coordinates` (`latitude`, `longitude`, `checkin_date`, `checkout_date`, `adults`, `currency_code`, `sort=popularity`), reads `data.results[]`
- Not used: `/stays/autocomplete` (returns HTTP 500 for every query)

**Normalizer** (`app/clients/normalizer.py`)

Converts provider-specific flight data into a unified format:

| Function                          | Description                                              |
|-----------------------------------|----------------------------------------------------------|
| `normalize_google_flights_flight()` | Prices already in requested currency; `bookingToken: null` coerced to `""`; `return_segments` empty |
| `normalize_kiwi_flight()`         | Prices already in requested currency; `return_segments` empty |
| `normalize_kiwi_hotel()`          | Reads `basicPropertyData` + `priceDisplayInfo...amountPerStay.amountUnformatted` (stay total, TWD) / nights; `booking_url` = Booking.com link by hotel id; 0.0 score with 0 reviews -> `user_rating` None |
| `deduplicate_flights()`           | Keeps lowest price per flight_number + departure_time    |
| `normalized_dict_to_flight_result()` | Converts normalized dict to `FlightResult` Pydantic model |
| `_parse_iso_duration()`           | Converts PT5H30M to minutes                              |

---

## Frontend Architecture

### Pages

| Page            | Path                  | Description                          |
|-----------------|-----------------------|--------------------------------------|
| Landing         | `/[locale]`                   | Marketing and introduction           |
| Search          | `/[locale]/search`             | Flight/hotel search form + results   |
| Compare         | `/[locale]/compare`            | Side-by-side comparison view         |
| Trip            | `/[locale]/trip`               | Trip planner and itinerary display   |
| Chat            | `/[locale]/chat`               | AI chat interface                    |
| Monitor         | `/[locale]/monitor`            | Price trend chart, subscription overview, notification history |
| Settings        | `/[locale]/settings/*`         | User preferences and subscriptions   |
| Auth Callback   | `/[locale]/auth/callback`      | OAuth redirect handler               |

### Components

| Component        | Description                            |
|------------------|----------------------------------------|
| `SearchForm`     | Multi-field search input               |
| `FlightCard`     | Flight result display card             |
| `HotelCard`      | Hotel result display card              |
| `CompareTable`   | Side-by-side comparison table          |
| `ChatWindow`     | Chat interface container               |
| `ChatMessage`    | Individual message display             |
| `ItineraryView`  | Day-by-day schedule renderer           |
| `Header`/`Footer`| Layout components                     |
| `LanguageSwitcher` | Locale toggle (zh-TW ↔ en)         |
| `RouteSelector`  | Subscribed route dropdown for monitor    |
| `PriceTrendChart`| Recharts line chart (per-source lines)   |
| `SubscriptionOverview` | Card grid with active toggles    |
| `NotificationHistory` | Alert history with status badges  |
| `Button`/`Input`/`Card` | Shared UI primitives            |

### Hooks

| Hook           | Purpose                                  |
|----------------|------------------------------------------|
| `useAuth()`    | Authentication state + Google login flow |
| `useSearch()`  | Search form state and result management  |
| `useChat()`    | SSE streaming, agent status, sends `session_id` back; `restoreSession()` reloads the saved session (id kept in localStorage) |
| `useTrip()`    | Trip CRUD management                     |
| `useCompare()` | Comparison logic and state               |
| `useMonitor()`  | Price history + notification fetching    |

### State Management (Zustand v5)

| Store          | State                                    |
|----------------|------------------------------------------|
| `searchStore`  | Search criteria, results, filters        |
| `tripStore`    | Current trip, flights, hotels, activities |
| `chatStore`    | Messages, session ID, loading state      |

### API Communication

The frontend communicates with the backend through a Next.js API proxy:

- **Rewrite rule:** `/api/:path*` is rewritten to `http://backend:8000/api/v1/:path*`
- **Development:** Uses Docker internal DNS (`http://backend:8000`) as fallback
- **Production:** Uses `NEXT_PUBLIC_API_URL` environment variable (set to the backend's public URL)

The `NEXT_PUBLIC_` prefix makes the variable available in the browser bundle.

---

## Monitor Service Architecture

The monitor is a headless Python daemon that runs alongside the main application. It shares the PostgreSQL database and Redis cache with the backend.

### Components

| Component          | Description                                                      |
|--------------------|------------------------------------------------------------------|
| `scheduler.py`     | APScheduler with three registered jobs                           |
| `detector.py`      | Anomaly detection for bug fares and gradual price drops          |
| `notifier.py`      | Notification dispatch (stub)                                     |
| `clients/`         | Kiwi + Google Flights RapidAPI clients with token-bucket rate limiter |

### Scheduled Tasks

| Task           | Frequency   | Description                                |
|----------------|-------------|--------------------------------------------|
| `price_scan`   | Every 4h    | Scan active subscriptions on Kiwi + Google Flights (concurrent, semaphore-bounded); bug-fare cross-validation and price-drop alerts |
| `deal_digest`  | Every 24h   | `price_history` (last 24h) + Kiwi `/deals/search` for DEFAULT_ORIGINS (TPE, KHH), top 10 each, tagged `deal` |
| `cleanup`      | Daily       | Purge stale price history (180d), notification logs (90d), and auto-deactivate expired subscriptions |

### Scan Flow: Fixed Departure Dates + Roundtrip

The monitor uses the subscription's `departure_date` from config (not `now + 14 days`) to search for prices. This ensures tracked prices match the user's actual travel dates.

**Route extraction logic:**
1. Read active subscriptions from DB, extract `origin`, `destination`, `departure_date`, `return_date`, `trip_type`, `date_flexibility` from each subscription's `config` JSONB.
2. Skip subscriptions with no valid `departure_date`. Deduplicate routes by `(origin, destination, departure_date, return_date)`.
3. For Bug Fare and Deal Digest subscriptions, `trip_type` defaults to `roundtrip`. For Price Drop, `trip_type` is user-configured (`oneway` or `roundtrip`).
4. For `oneway` trips, `return_date` is omitted from search queries.
5. Legacy subscriptions without `departure_date` fall back to `today + 14 days`.

**Roundtrip support:**
Both monitor clients (Kiwi, Google Flights) accept an optional `return_date` parameter. When provided, the client searches for roundtrip fares. Price history records include both `departure_date` and `return_date` columns.

**Expired subscription cleanup:**
The `cleanup` task auto-deactivates subscriptions whose `departure_date` has passed (i.e., `config->>'departure_date' < today`), preventing unnecessary API calls for past travel dates.

### Detection Algorithms

The `detector.py` module implements two detection strategies:

1. **Bug fare detection** -- identifies anomalously low prices that deviate significantly from historical averages, suggesting potential pricing errors. Each source's check is cross-validated against the other source's minimum price (Kiwi vs Google Flights).
2. **Price drop trend analysis** -- tracks gradual price decreases over time and triggers alerts when a watched route drops below a user-defined threshold. `price_scan` makes one `check_and_notify_price_drops` call per route, using the cheapest fare across both sources versus the previous stored price (read before new rows are stored). Before 0.7.0 this ran only on the Amadeus path and was silently dead after Amadeus shut down in July 2026.

### Workload Balance & Scalability

The monitor daemon is designed to scale from a handful of routes to thousands of active subscriptions. The current implementation uses **Level 1** (semaphore-bounded concurrency); higher levels are documented as future upgrade paths.

#### Current: Level 1 — Semaphore-Bounded Concurrency

```
scan_prices()
  ├── _get_active_routes(db)          # 1 DB query
  ├── asyncio.Semaphore(SCAN_CONCURRENCY)  # default 10
  └── asyncio.gather(
        _bounded_scan(route_1),       # each route: 2 parallel API calls + own DB session
        _bounded_scan(route_2),
        ...
        _bounded_scan(route_N),
      )
```

- Each route gets its own DB session (concurrent-safe)
- Up to `SCAN_CONCURRENCY` (default 10) routes are scanned in parallel
- Within each route, both API sources are queried in parallel via `asyncio.gather`
- In practice the binding constraint is API quota, not concurrency: the RapidAPI free tiers allow roughly 110 (Google Flights) + 120 (Kiwi) requests/month, shared with the backend, so only a handful of route scans per day are affordable
- Effective throughput: ~10 routes/cycle → ~N/10 cycles for N routes
- Config: `MAX_ROUTES_PER_SCAN=500`, `SCAN_CONCURRENCY=10`

| Subscriptions | Unique Routes (est.) | Scan Time (est.) | Status |
|---------------|---------------------|-------------------|--------|
| < 100         | ~50                 | < 2 min           | Current capacity |
| 100–500       | ~200                | ~5 min            | Raise SCAN_CONCURRENCY to 20 |
| 500–1000      | ~400                | ~10 min           | Level 2 recommended |

#### Level 2 — Time-Sliced Batch Scanning

Split routes into time slots to spread API load across the scan interval:

```
# Instead of scanning all routes every 4h:
# Assign each route a slot: slot = hash(route_key) % num_slots
# Each scan cycle only processes routes in the current slot
# Every route still gets scanned once per interval
```

- `num_slots = 4` → each hourly run processes ~25% of routes
- Reduces per-cycle API burst; same total coverage
- Trigger: >200 unique routes or API rate limit errors become frequent

#### Level 3 — Priority-Based Scheduling

Assign scan priority based on subscription type and urgency:

| Priority | Criteria                            | Scan Interval |
|----------|-------------------------------------|---------------|
| High     | Bug Fare subscriptions              | Every 2h      |
| Medium   | Price Drop, departure < 14 days     | Every 4h      |
| Low      | Price Drop, departure > 30 days     | Every 8h      |
| Lowest   | Deal Digest (bulk)                  | Every 12h     |

- Priority queue replaces fixed interval
- Routes approaching departure date get scanned more frequently
- Trigger: >500 unique routes or need to optimize API quota allocation

#### Level 4 — Worker Queue Architecture

Decouple scheduling from execution using a message queue:

```
Scheduler (1 instance)
  └── enqueue routes → Redis Queue (Bull/Celery)
                          └── Worker 1 (processes routes, has own API rate limiter)
                          └── Worker 2
                          └── Worker N
```

- Horizontal scaling: add workers to increase throughput
- Each worker can use a different RapidAPI key to multiply rate limits
- Failed routes auto-retry with exponential backoff
- Trigger: >1000 unique routes or need multi-instance deployment

#### Level 5 — API-Layer Optimizations

Reduce total API calls regardless of architecture:

- **Google Flights `get_price_graph`**: one call returns ±N days of prices (replaces N individual searches)
- **Kiwi `/deals/search`**: one call returns deals to many destinations from the same origin
- **Paid API tiers**: higher rate limits, bulk endpoints

These optimizations are independent of the concurrency model and can be applied at any level.

#### ADR: Why Semaphore Over Worker Queue

For the current scale (< 500 routes), a semaphore-based approach was chosen over a full worker queue because:

1. **Simplicity**: no additional infrastructure (Redis queue, Celery) beyond what's already deployed
2. **Single process**: monitor daemon is a single container; adding workers requires orchestration changes
3. **Sufficient throughput**: 500 routes × 2 sources × ~2s/call ÷ 10 concurrency ≈ 3.5 min/scan, well within the 4h interval (API quota, not throughput, is the real limit on the free tiers)
4. **Upgrade path**: the `_scan_route` function is already isolated and stateless — migrating to a worker queue only requires wrapping it as a Celery/Bull task

---

## Authentication and Authorization

### OAuth Flow

```
1. Browser        GET /auth/google
2. Browser   -->  Google OAuth consent screen
3. Google    -->  GET /auth/google/callback?code=...
4. Backend        Exchange code for Google user profile
5. Backend        Create or update User in DB
6. Backend        Issue JWT access + refresh tokens
7. Browser        Stores tokens; sends access token in Authorization header
```

### JWT Token Configuration

| Token          | TTL     | Payload                         | Algorithm |
|----------------|---------|----------------------------------|-----------|
| Access token   | 30 min  | user_id, email, tier             | HS256     |
| Refresh token  | 7 days  | Used to mint new access tokens   | HS256     |

Signing secret: `JWT_SECRET_KEY` environment variable.

### User Tiers

| Tier      | Capabilities                                                     |
|-----------|------------------------------------------------------------------|
| **Basic** | Search, compare, trips, chat, 1 subscription                    |
| **Premium** | All Basic features + direct flight search, adventure mode, unlimited subscriptions |

Tier switching is available for development and testing only when `ALLOW_TIER_SWITCH=true` is set in the environment.

---

## Data Flow and Integration

### Multi-Source Flight Search

```
SearchService.search_flights()
  │
  └── _fetch_normalized_flights()       # shared with search_direct (max_stops=0)
        │
        ├── [parallel] GoogleFlightsClient.search_flights()
        └── [parallel] KiwiClient.search_flights()
        │   asyncio.gather(..., return_exceptions=True); a failing source is logged and skipped
        ▼
        normalize_google_flights_flight(item)
        normalize_kiwi_flight(itinerary)
        │
        ▼
        filter stops <= max_stops         # applied to all sources after normalization
  │
  ▼
  deduplicate_flights()     # lowest price per flight_number + departure_time
  │
  ▼
  Cache results in Redis    # keyed by search params, short TTL
  │
  ▼
  Return SearchResponse { flights, total_results, sources }
```

### Hotel Search

```
SearchService.search_hotels(location, check_in, check_out, adults)
  │
  ├── Redis hotel_geo:kiwi:<location>  (7-day TTL)
  │     └── miss: KiwiClient.geocode(location)   # /flights/auto-complete -> city gps
  ▼
  KiwiClient.search_hotels_by_coordinates(lat, lng, ...)   # sort=popularity, TWD
  ▼
  normalize_kiwi_hotel(result, nights)   # stay total / nights = price per night
```

Kiwi is the only hotel source. Its stays data is Booking.com's, so `booking_url` links the hotel on Booking.com by id (`searchresults.html?dest_id=<id>&dest_type=hotel`, dates and guests prefilled); the canonical hotel page needs a slug that costs one extra call per hotel. Live check (2026-12-09): Tokyo returned 60 hotels priced in TWD.

### Adventure Search

`/search/adventure` calls Kiwi `/deals/search` (`query=<origin IATA>`, currency TWD) and reads `data.itineraries[]` (`destination.code`, `destination.city.name`, `destination.city.country.name`, `price.amount` as a TWD string, `departureDate`). Kiwi chooses the travel dates itself and cannot be queried by date, so deals departing before `date_from` are dropped. Results carry provider label `kiwi`.

### Currency

Google Flights and Kiwi return prices in the requested currency (TWD), so flight and hotel flows no longer fetch exchange rates.

| Component                | Description                                                    |
|--------------------------|----------------------------------------------------------------|
| `app/lib/currency.py`   | Fetches exchange rates from `open.er-api.com` (no API key needed), cached in Redis for 6 hours; kept for currency features, not called by search flows |
| `app/api/v1/geo.py`     | Detects user's currency from IP via `ip-api.com`, cached in Redis for 24 hours |

Kiwi flight search is passed the user's currency (0.7.1); compare uses TWD for both sources.

### RapidAPI Rate Limiting

Both Google Flights and Kiwi operate through RapidAPI's free tier. Observed monthly quotas (from response headers): Google Flights 110 requests, Kiwi 120 requests, shared between the backend and the monitor. The `RapidAPIBaseClient` handles HTTP 429 responses gracefully by returning empty results and backing off that host for 1 hour. The monitor service uses an additional token-bucket rate limiter to stay within API quotas.

---

## Email and Notification System

### Subscription Email Lifecycle

1. User creates a subscription via the API.
2. A verification email is sent to the `SubscriptionEmail` address.
3. User clicks the verification link (token-based, valid for 7 days, single-use).
4. Once verified, price alerts are sent to the address.
5. Each email includes an unsubscribe link with a unique token.

### Email Templates (Jinja2)

| Template                     | Trigger                              |
|------------------------------|--------------------------------------|
| `bug_fare_alert.html`        | Anomalously low fare detected        |
| `price_drop_alert.html`      | Price decreased for a watched route  |
| `deal_digest.html`           | Weekly digest of deal opportunities  |
| `email_verification.html`    | Email address verification request   |

### SMTP Configuration

| Variable        | Default           | Description          |
|-----------------|-------------------|----------------------|
| `SMTP_HOST`     | `smtp.gmail.com`  | SMTP server hostname |
| `SMTP_PORT`     | `587`             | TLS port             |
| `SMTP_USER`     | --                | Email account        |
| `SMTP_PASSWORD`  | --               | App password         |
| `EMAIL_FROM`    | `noreply@travel-ai.com` | Sender address |
| `EMAIL_FROM_NAME`| `Travel-AI`      | Sender display name  |

---

## Infrastructure and Deployment

### Docker Compose (Development)

Development uses `docker-compose.yml` with `docker-compose.override.yml` for hot-reload volume mounts:

```bash
docker compose up --build
```

All five services start: backend (:8000), frontend (:3000), monitor, db (host :5433 mapped to container :5432, to avoid clashing with a local PostgreSQL), redis (:6379). Containers still reach the database at `db:5432`.

### Docker Build Targets

Each Dockerfile uses multi-stage builds:

| Service    | Development Target       | Production Target             |
|------------|--------------------------|-------------------------------|
| `backend`  | `uvicorn --reload`       | `uvicorn --workers 4`         |
| `frontend` | `npm run dev` (HMR)     | `npm start` (production build)|
| `monitor`  | `python -m app.main`     | `python -m app.main`          |

### Self-hosting over Tailscale (current)

```bash
./scripts/tailscale-up.sh        # build, start, share on the tailnet
./scripts/tailscale-up.sh down   # stop sharing
```

`docker-compose.tailscale.yml` runs the production images with the same containers and database volume as development. `tailscale serve` terminates HTTPS on port 8443 (`TAILSCALE_PORT`) with one origin:

| Path      | Target                         |
|-----------|--------------------------------|
| `/`       | frontend (`127.0.0.1:3000`)    |
| `/api/v1` | backend (`127.0.0.1:8000`), used by the Google callback and email links |

It is not public (no Funnel), and `/admin` is not routed. All container ports are published on `127.0.0.1` only. `<url>/api/v1/auth/google/callback` must be an authorized redirect URI of the Google OAuth client. The app is available only while this machine is on.

**Backups:** a systemd user timer runs `scripts/backup-db.sh` daily at 02:30 UTC, before the monitor's cleanup job. Each `pg_dump` is restored into a scratch database before it counts as a backup; the newest 30 are kept in `~/backups/travel-ai`. `scripts/restore-db.sh` restores into a new database and swaps it in only on success. The files are on the same disk as the database, so they do not protect against losing the machine. Redis is not backed up (cache only).

### Railway Deployment (on hold)

Each service has a `railway.toml` with Dockerfile builder configuration. Railway provides managed PostgreSQL and Redis add-ons.

**CI/CD via GitHub Actions:**

| Workflow       | Trigger              | Steps                                           |
|----------------|----------------------|--------------------------------------------------|
| `test.yml`     | All pushes and PRs   | Spin up PostgreSQL service container, lint (`ruff check`), type-check (`mypy`), run `pytest` for backend and monitor; frontend lint, types and Vitest; Playwright E2E against the production build; `scripts/smoke-prod.sh` |
| `deploy.yml`   | Tests succeeded on a push to `main` (`workflow_run`), or manual | Deploy backend/frontend/monitor to Railway in parallel (matrix); skipped while `RAILWAY_TOKEN` is unset |

Required GitHub secret: `RAILWAY_TOKEN`.

- **Migrations:** `backend/railway.toml` runs `alembic upgrade head` as `preDeployCommand`; a failed migration stops the deploy.
- **Port:** the backend listens on Railway's `PORT` (default 8000).
- **Database URL:** `postgres://` and `postgresql://` are rewritten to `postgresql+asyncpg://` in the settings.
- **API URL:** `NEXT_PUBLIC_API_URL` is a build argument of the frontend image. `next build` writes the `/api` proxy target into its output, so changing it needs a rebuild.

### VM Deployment (Alternative)

```bash
docker compose -f docker-compose.prod.yml up -d
```

Uses production build targets, no volume mounts, reads environment variables directly (no `.env` file). A one-off `migrate` service applies migrations before backend and monitor start. Includes a Caddy reverse proxy for automatic TLS via Let's Encrypt.

`scripts/smoke-prod.sh` builds and runs this stack (without Caddy) with throwaway values, locally or in CI.

### Secrets Management

| Environment | Storage              | Method                        |
|-------------|----------------------|-------------------------------|
| Development | `.env` file          | Local file (gitignored)       |
| Production  | Railway Dashboard    | Platform environment variables |

Secrets are never committed to version control. Because the repository is public, backend and monitor refuse to start outside `development`/`test` when `SECRET_KEY` or `JWT_SECRET_KEY` is empty or a value from this repo. Production images set `ENV=production`.

**Admin panel:** `/admin` (SQLAdmin) reads and edits all data. It is mounted only when `ADMIN_ENABLED=true`, which requires `ADMIN_PASSWORD`; login is a signed session cookie (8 hours, `SameSite=Strict`, HTTPS-only in production).

### Environment Variables

See `.env.example` for the complete list. Key variable groups:

| Group         | Variables                                                              |
|---------------|------------------------------------------------------------------------|
| App           | `ENV`, `DEBUG`, `SECRET_KEY`, `FRONTEND_URL`, `BACKEND_URL`, `ALLOW_TIER_SWITCH` |
| Database      | `POSTGRES_*`, `DATABASE_URL`                                           |
| Redis         | `REDIS_HOST`, `REDIS_PORT`, `REDIS_URL`                               |
| Google OAuth  | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`     |
| JWT           | `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, `JWT_REFRESH_TOKEN_EXPIRE_DAYS` |
| Admin         | `ADMIN_ENABLED` (default `false`), `ADMIN_USERNAME`, `ADMIN_PASSWORD`  |
| AI            | `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` (default `claude-sonnet-5-5`)   |
| RapidAPI      | `RAPIDAPI_KEY` (shared by Google Flights + Kiwi), `RAPIDAPI_KIWI_HOST`, `RAPIDAPI_GOOGLE_FLIGHTS_HOST` |
| Email         | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM`, `EMAIL_FROM_NAME` |
| Frontend (prod) | `NEXT_PUBLIC_API_URL`                                                |

---

## Testing Architecture

### Test Summary

| Component               | Test Count | Key Areas                                          | Requires DB |
|-------------------------|------------|-----------------------------------------------------|-------------|
| Backend Clients         | 48         | RapidAPI base, Google Flights, Kiwi, normalizer, dedup, currency | No |
| Backend Lib             | 6          | Currency conversion (`convert_price`)                | No          |
| Backend Agents          | 9          | BaseAgent ABC, SearchAgent tool dispatch, gateway hubs | No       |
| Backend Services        | 2          | SearchService multi-source, HotelSearch stub         | No          |
| Backend API             | 14         | Auth, search, trips, subscriptions CRUD, auth guards | Yes         |
| Backend Models          | 4          | User CRUD, preferences, tier, relationships          | Yes         |
| Backend Subscriptions   | 8          | Email add/verify, subscription CRUD, max limits      | Yes         |
| Monitor                 | 10         | Price detection, rate limiting, tasks                | No          |
| **Total**               | **105**    |                                                      |             |

### Test Categories

**Unit tests (no infrastructure required):**

- `tests/test_clients/` -- API client mocking with `respx`, normalizer logic, deduplication, currency conversion
- `tests/test_lib/` -- Utility tests (currency converter)
- `tests/test_agents/` -- Agent instantiation, tool execution, gateway hub resolution
- `tests/test_services/` -- Service logic with mocked clients (Google Flights, Kiwi)

These suites have their own `conftest.py` that overrides the root `setup_database` fixture with a no-op.

**Integration tests (require PostgreSQL):**

- `tests/test_api/` -- Full HTTP request/response via `httpx.AsyncClient` + ASGI transport
- `tests/test_models/` -- SQLAlchemy ORM operations against real PostgreSQL
- `tests/test_subscriptions/` -- Email verification flows, subscription lifecycle

These use the root `conftest.py` which creates/drops tables per test via `setup_database` (autouse).

### Test Database

- Tests use a separate database `travelai_test` (derived from `DATABASE_URL` by replacing the DB name).
- Tables are created before each test and dropped after for full isolation.
- The root `conftest.py` uses `db:5432` directly inside containers and rewrites the Docker Compose internal hostnames on the host (`@db:<port>` to `@localhost:5433`, overridable via `POSTGRES_HOST_PORT`; `redis://redis:` to `redis://localhost:`) so pytest works on the host machine without manual environment variable overrides.

### Mocking Strategy

| Target                              | Technique                                | Test Location          |
|-------------------------------------|------------------------------------------|------------------------|
| External HTTP APIs (RapidAPI: Google Flights, Kiwi) | `respx` (mock httpx)     | `test_clients/`        |
| Service-level clients               | `unittest.mock.AsyncMock` + `patch.object` | `test_services/`    |
| Database (for unit tests)           | `conftest.py` no-op override of `setup_database` | `test_agents/`, `test_clients/`, `test_services/` |
| User fixtures (unit tests)          | `MagicMock(spec=User)`                   | `test_services/conftest.py` |
| User fixtures (integration tests)   | Real DB insert via `db_session`          | root `conftest.py`     |
| FastAPI dependency injection        | `app.dependency_overrides[get_db]`       | root `conftest.py`     |

### CI Pipeline

The `.github/workflows/test.yml` workflow runs on all pushes and PRs:

1. Spin up PostgreSQL 16 service container.
2. Install backend + monitor dependencies via `uv`.
3. Run `ruff check` and `mypy` (lint + type check).
4. Run `pytest` for backend and monitor.

Note: CI does not spin up Redis. Tests that require Redis should degrade gracefully.

---

## Architecture Decision Records

### ADR-1: PostgreSQL over SQLite

**Decision:** Use PostgreSQL 16 as the primary database.

**Rationale:**
- Native JSONB support for flexible metadata storage (raw API responses, schedules, messages).
- ARRAY column types for preference lists (airlines, alliances, cabin classes).
- Native UUID support for primary keys.
- Async driver (`asyncpg`) for non-blocking I/O with FastAPI.
- Production-grade replication, backups, and connection pooling.

### ADR-2: Multi-Source Flight Search with Normalizer

**Status:** Superseded by ADR-10 (source list). The parallel-query + normalizer pattern still applies; the set of sources changed.

**Decision:** Query Amadeus, Skyscanner, and Kiwi in parallel and normalize results into a unified format.

**Rationale:**
- No single API provides comprehensive global coverage.
- Parallel execution eliminates sequential latency.
- The normalizer layer isolates provider-specific data formats from business logic.
- Deduplication ensures users see the best price per flight.

### ADR-3: Coordinator Agent Pattern

**Decision:** Use a coordinator agent that dispatches to specialist agents rather than a monolithic AI agent.

**Rationale:**
- Each specialist agent has a focused tool set and system prompt, improving response quality.
- The coordinator can dispatch to multiple agents in parallel for complex queries.
- Adding a new capability means adding a new specialist without modifying existing ones.

### ADR-4: Railway for Production Hosting

**Status:** On hold since 0.9.0. The app is self-hosted over Tailscale for personal use; Railway remains the option for a public release.

**Decision:** Deploy to Railway as the primary production platform.

**Rationale:**
- Native multi-service Docker Compose support.
- Managed PostgreSQL and Redis add-ons (reduced operational overhead).
- Environment variable management for secrets (no `.env` files in production).
- Auto-deploy on git push with integrated CI/CD.
- Cost-effective pricing tiers.

### ADR-5: Configurable Frontend API URL

**Decision:** Make the frontend API URL configurable via `NEXT_PUBLIC_API_URL` with a Docker DNS fallback.

**Rationale:**
- Development uses Docker internal DNS (`http://backend:8000`).
- Production uses a public URL (e.g., Railway's generated URL).
- The `NEXT_PUBLIC_` prefix ensures the variable is available in the browser bundle.

### ADR-6: Alembic for Schema Migrations

**Decision:** Use Alembic for all database schema changes.

**Rationale:**
- Version-controlled schema changes with rollback capability.
- Safe production deployments with migration ordering.
- Reproducible environments across development, CI, and production.
- Team collaboration on concurrent schema changes.

### ADR-7: Redis for Ephemeral Caching

**Decision:** Use Redis for search result caching, exchange rates, and session data.

**Rationale:**
- Search results are ephemeral (prices change frequently) and benefit from short-TTL caching.
- Exchange rates are fetched from an external API and cached for 6 hours to avoid excessive calls.
- IP-based currency detection is cached for 24 hours.
- Redis provides atomic operations and TTL expiry without additional application logic.

### ADR-8: SSE for Chat Streaming

**Decision:** Use Server-Sent Events (SSE) for AI chat responses rather than WebSockets.

**Rationale:**
- Chat is a unidirectional stream (server to client) during response generation.
- SSE is simpler to implement and debug than WebSocket connections.
- Native browser support via `EventSource` API.
- Compatible with HTTP/2 and standard reverse proxies without special configuration.

**Flow (0.8.0):** `POST /chat` commits the chat session, then streams. The coordinator runs `BaseAgent.run_stream()`: Claude's text is streamed as `text` events, and each dispatch tool call becomes a `status` event naming the specialist agents (specialists themselves run non-streaming). After the stream, the plain-text history is saved in a separate DB session (the request session may be closed by then) and `done` returns `session_id`, which the frontend sends back on the next message. History holds only user/assistant text (last 20 messages); tool calls are not replayed, so a stored reply is prefixed with `[Tools used: ...]`, and the coordinator prompt says such replies came from real tool results. Without that, Claude later claimed its earlier (real) figures were invented. The frontend keeps only `session_id` in localStorage (zustand `persist`); after a page reload `GET /chat/{session_id}` returns the stored messages without the prefix, and a session that is gone (404) is forgotten. "New chat" clears the id.

### ADR-9: next-intl for Frontend i18n

**Decision:** Use `next-intl` with URL path prefix (`localePrefix: "as-needed"`) for frontend internationalization.

**Rationale:**
- Best integration with Next.js 15 App Router (`[locale]` dynamic segment, server/client components).
- `localePrefix: "as-needed"` — default locale (zh-TW) has no URL prefix; `/en/*` for English. Clean URLs for primary audience.
- Built-in middleware for locale detection and routing.
- ICU message format for plurals and interpolation.
- Locale resolution order: URL path prefix → Accept-Language header → default (zh-TW).
- Backend locale resolution: Accept-Language header → user `preferred_language` in DB → default (zh-TW).

### ADR-10: Drop Amadeus and Skyscanner; Google Flights + Kiwi Only

**Status:** Accepted (v0.7.0, 2026-12-10). Supersedes the source list in ADR-2.

**Context** (live testing on 2026-12-09):
- Amadeus shut down its Self-Service APIs on 2026-07-17. `test.api.amadeus.com` no longer resolves in DNS and keys cannot be renewed; only the Enterprise tier with a commercial contract remains. Since July, every Amadeus-backed path failed: `/search/direct` returned HTTP 500, adventure search was always empty, and monitor price-drop alerts (which ran only on the Amadeus path) silently stopped.
- Skyscanner (RapidAPI fly-scraper) hotel search returns `{"status":false,"status_code":410,"message":"NO DATA!"}`. Google Flights and Kiwi already cover flights.
- Kiwi `/stays/autocomplete` returns HTTP 500 for every query.
- Observed RapidAPI free quotas (response headers): Google Flights 110 requests/month, Kiwi 120 requests/month.

**Decision:**
- Use Google Flights (primary) and Kiwi (second flight source, hotels, deals) as the only data sources. Remove the Amadeus and Skyscanner clients, normalizers, and config (`AMADEUS_API_KEY`, `AMADEUS_API_SECRET`, `AMADEUS_BASE_URL`, `RAPIDAPI_SKYSCANNER_HOST`) from backend and monitor.
- Flight search, compare, direct search, SearchAgent and PriceAgent query both sources in parallel with `asyncio.gather(..., return_exceptions=True)`; apply `max_stops` after normalization to all sources.
- Hotel search geocodes via Kiwi `/flights/auto-complete` (cached 7 days) and searches Kiwi `/stays/search/by-coordinates`.
- Adventure search and monitor `deal_digest` use Kiwi `/deals/search`.
- Monitor `price_scan` cross-validates bug fares between the two sources and restores price-drop alerts using the cheapest fare across both.
- Flight flows stop fetching exchange rates (they existed only for Amadeus EUR prices); `app/lib/currency.py` stays for `/geo/currency`.
- Keep historical `price_history` rows with source `amadeus` / `skyscanner` (no migration); the frontend `PriceTrendChart` keeps their colors.

**Consequences:**
- Single hotel source (Kiwi). Booking links go through Booking.com's search page by hotel id, not the canonical hotel page.
- No return legs: the Google Flights and Kiwi normalizers leave `return_segments` empty, so roundtrip results show the outbound leg only.
- Very low quotas (about 230 requests/month combined, shared by backend and monitor). Monitoring must be sparse, limited to a handful of route scans per day.
- Price-drop alerts work again after being dead since July 2026.
- Adventure mode cannot honor the requested dates: Kiwi chooses deal dates, and deals before `date_from` are dropped.
- Google Flights sometimes returns `bookingToken: null` on roundtrip results; it is coerced to `""` to avoid a pydantic validation 500.

---

## Known Limitations

The following areas are currently stubs or incomplete:

| Area                          | Status                                           |
|-------------------------------|--------------------------------------------------|
| Caddyfile                     | Referenced in `docker-compose.prod.yml` but not created |
| Roundtrip return legs         | Google Flights and Kiwi normalizers leave `return_segments` empty; roundtrip results show outbound only (ADR-10) |
| API quota                     | RapidAPI free tiers: Google Flights 110 + Kiwi 120 requests/month, shared by backend and monitor (ADR-10) |
