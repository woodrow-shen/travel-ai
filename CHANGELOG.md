# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Conventional Commits](https://www.conventionalcommits.org/).

**Versioning**: `MAJOR.MINOR.PATCH` — Minor (new features, API changes) and patch (bug fixes, tests, docs) are bumped by the dev team. Major bumps (1.0.0, 2.0.0, ...) are owner-decided only.

## [0.9.1] - 2026-12-27

### Added

- **Daily database backup**: `scripts/backup-db.sh` writes to `~/backups/travel-ai`, restores every backup into a scratch database to prove it works, and keeps the newest 30. `scripts/install-backup-timer.sh` schedules it daily with systemd and catches up after the computer was off
- **Restore**: `scripts/restore-db.sh <file>` backs up the current data first and replaces the database only when the restore succeeded

## [0.9.0] - 2026-12-27

### Added

- **Self-hosting over Tailscale**: `scripts/tailscale-up.sh` runs the production images on this machine and shares them over HTTPS with your own tailnet only (`docker-compose.tailscale.yml`)

### Changed

- **Ports on localhost only**: Backend, frontend, PostgreSQL and Redis are no longer reachable from the local network

### Fixed

- **Chat streaming in production**: Replies arrived all at once because `next start` compressed the stream. The response now sends `no-transform`
- **Secrets in startup errors**: Settings errors no longer print the configured values to the log

## [0.8.2] - 2026-12-27

### Security

- **`/admin` needs a login**: The admin panel was on by default and open to anyone, with full read, edit and delete access. It is now off by default; `ADMIN_ENABLED=true` also requires `ADMIN_PASSWORD` (user name: `ADMIN_USERNAME`, default `admin`)
- **Public default secrets refused**: Outside development and test, backend and monitor do not start when `SECRET_KEY` or `JWT_SECRET_KEY` is empty or a value published in this repo. Production images default to `ENV=production`
- **Dependencies**: Next.js 15.5.31, next-intl 4.17.5 and patched transitive packages. `npm audit --omit=dev` reports no vulnerabilities

### Fixed

- **Frontend production image**: Failed to build because `public/` did not exist. It now also installs from the lock file (`npm ci`)
- **`NEXT_PUBLIC_API_URL` had no effect**: The API proxy target is written at build time, so the Dockerfile now takes it as a build argument
- **Database migrations on deploy**: Run before each Railway deploy (`preDeployCommand`) and by a one-off `migrate` service in `docker-compose.prod.yml`
- **Railway compatibility**: Backend listens on `PORT`; `postgres://` and `postgresql://` URLs are switched to the async driver
- **`docker-compose.prod.yml`**: Passes the JWT, RapidAPI, SMTP and admin variables that were missing
- **E2E tests**: 25 of 91 were outdated since 0.4.0 and failed

### Added

- **`scripts/smoke-prod.sh`**: Builds the production images, runs them with throwaway values and checks migrations, API proxy, `/admin` and secrets
- **CI**: Runs the E2E suite against the production build, and the production smoke test

## [0.8.1] - 2026-12-10

### Added

- **`GET /chat/{session_id}`**: Returns the messages of one of the user's chat sessions (404 for others), with the internal `[Tools used: ...]` prefix removed
- **"New chat" button**: Clears the conversation and starts a new session

### Fixed

- **Reload lost the chat**: Messages and `session_id` lived only in memory, so a page reload started a new conversation and Claude forgot the context. The session id is now kept in localStorage and the messages are loaded again from the server

## [0.8.0] - 2026-12-10

### Added

- **AI chat page**: `/chat` now shows the chat window instead of a "coming soon" placeholder, and the header link is enabled. Chat UI strings are localized in all 12 languages
- **Streamed replies and progress**: The coordinator's reply is streamed from Claude as it is written (`BaseAgent.run_stream`). While specialists work, `status` events (`{"agents": ["search"]}`) show progress such as "Searching flights and hotels"
- **Conversation memory**: The history is saved after each reply and `done` returns `session_id`, which the frontend sends with the next message, so follow-up questions keep their context. The last 20 user/assistant messages are sent to Claude

### Fixed

- **Chat text showed raw JSON**: The frontend appended the SSE payload (`{"content": ...}`) and tool-call JSON to the chat bubble
- **Chat history never saved**: Replies were stored as Anthropic SDK objects with duplicated turns, and the frontend never sent `session_id`. History is now plain user/assistant text saved in its own DB session after streaming. Replies built from tools are stored with a `[Tools used: ...]` prefix, and the coordinator prompt explains it; without it Claude later claimed its earlier, real results were made up
- **Unknown chat session**: `session_id` that does not belong to the user returns 404

### Removed

- **SSE `data` events for tool calls**: Replaced by `status` events

## [0.7.4] - 2026-12-10

### Fixed

- **RapidAPI quota exhaustion**: When the monthly quota ran out, the clients swallowed the 429 and every search returned an empty list, so users saw "no results". Now, when a search comes back empty and a source it used is backing off after a 429, `QuotaExceededError` is raised. Flight, hotel, direct and adventure search and flight compare return HTTP 503 `{"detail": <localized message>, "code": "quota_exceeded"}` with `Retry-After: 3600`. The frontend already shows `detail`. Agent tools return the message as a tool error so Claude tells the user. Partial results from a still-working source are returned as before
- **429 logging**: Backend and monitor log the 429 response body, which says whether the monthly quota or a rate limit was hit

## [0.7.3] - 2026-12-10

### Fixed

- **Deploy workflow**: `deploy.yml` failed in 0 s on every push since March, because it called `test.yml` as a reusable workflow and `test.yml` has no `workflow_call` trigger. Deploy now starts after the Tests workflow succeeds on a push to `main` (no duplicate test run), can be started manually, and skips the deploy jobs with a notice while the `RAILWAY_TOKEN` secret is not set

## [0.7.2] - 2026-12-10

### Fixed

- **Hotel booking link (KI-11)**: Hotel results had an empty `booking_url`. Kiwi stays results are Booking.com data, and `basicPropertyData.id` is the Booking.com hotel id (confirmed with `/stays/get-detail`, which returns that hotel's booking.com page). `booking_url` now links that hotel on Booking.com (`searchresults.html?dest_id=<id>&dest_type=hotel`) with check-in, check-out, guests and currency filled in. No extra API calls

## [0.7.1] - 2026-12-10

### Added

- **RapidAPI response cache**: Identical GET requests (same host, path and params) are served from Redis for `RAPIDAPI_CACHE_TTL` seconds (default 1800, 0 disables). Error and empty answers are not cached. Saves the small monthly quotas
- **Kiwi roundtrip return legs**: `normalize_kiwi_flight` reads `outbound`/`inbound` sectors and fills `return_segments`

### Fixed

- **Kiwi currency**: Flight search now passes the user's currency to Kiwi (was always TWD)
- **Kiwi stops**: The client sent `stops=0` by default, which Kiwi treats as direct-only, so connecting flights were never returned and routes without a direct flight came back empty. Default is now up to 2 stops; direct search still asks for `stops=0`
- **Kiwi flight normalizer**: Real responses use a dict for `bookingOptions`, so the booking URL was always empty; it is now read and made absolute. Connecting flights showed the first stop as destination; they now show the final destination and arrival time
- **Monitor Kiwi price extraction**: Read `price.raw`/`legs`, which real responses do not have, so Kiwi prices were never recorded. Now reads `price.amount` and the sector segments
- **alembic.ini**: Hardcoded dev DB URL removed; `alembic/env.py` already sets it from `DATABASE_URL`

### Changed

- **Tests**: Kiwi flight fixtures (one-way direct, one-way with a stop, roundtrip) captured from real responses for backend and monitor

## [0.7.0] - 2026-12-10

### Removed

- **Amadeus**: Amadeus shut down its Self-Service APIs on 2026-07-17 and `test.api.amadeus.com` no longer resolves. The backend and monitor clients, the normalizer and the `AMADEUS_*` settings are removed
- **Skyscanner**: Removed as a data source: its hotel search returns 410 `NO DATA!`. The backend and monitor clients, the normalizers and `RAPIDAPI_SKYSCANNER_HOST` are removed
- **EUR exchange-rate fetch in flight search**: It was only needed for Amadeus prices. `app/lib/currency.py` stays for `/geo/currency`

### Changed

- **Flight sources**: Search, compare, SearchAgent and PriceAgent now query Google Flights (primary) and Kiwi in parallel. If one source fails, results come from the other
- **Hotel search**: Uses Kiwi only, because `/stays/autocomplete` returns 500. It finds the city's coordinates with Kiwi `/flights/auto-complete` (cached in Redis for 7 days), then calls `/stays/search/by-coordinates` with the correct `checkin_date`/`checkout_date`/`currency_code` params. `normalize_kiwi_hotel` is rewritten for that response
- **Adventure search**: Uses Kiwi `/deals/search`, skipping deals that depart before `date_from`
- **Deal digest (monitor)**: Combines Kiwi deals for TPE and KHH with the last 24h of price history
- **Default Claude model**: Changed to `claude-sonnet-5-5`, because `claude-sonnet-4-20250514` was retired on 2026-06-15
- **Dev database host port**: Changed to 5433 so the db container no longer loses networking when another local Postgres holds 5432. Test conftest connects to `db` directly inside containers and to `localhost:5433` on the host
- **Tests**: Kiwi fixtures are now captured from real API responses, and API tests mock every external call to protect the small RapidAPI monthly quotas

### Fixed

- **Premium direct search**: Returned 500 since the Amadeus shutdown. It now searches Google Flights and Kiwi for nonstop flights
- **`max_stops` filter**: Was only sent to Amadeus. It is now applied to results from every source
- **Price-drop alerts**: Only ran on the Amadeus path, so none were sent after the shutdown. They are now checked once per route using the cheapest fare across sources
- **Null booking token**: Google Flights roundtrip results with `bookingToken: null` no longer crash result conversion
- **Kiwi deals parsing**: Now reads `data.itineraries`. It used to read `data.deals`, which was always empty

## [0.6.1] - 2026-03-20

### Added

- **SQLAdmin database browser**: Dev/ops admin panel at `/admin` with ModelViews for all 11 database models, controlled by `ADMIN_ENABLED` setting

### Fixed

- **Frontend 500 error**: Added `/app/.next` anonymous volume in `docker-compose.override.yml` to prevent stale manifest files from host bind mount
- **Roundtrip route display**: Use `↔` arrow for roundtrip routes and `→` for oneway across monitor and subscription UI

## [0.6.0] - 2026-03-20

### Changed

- **Monitor scan logic**: Refactored from `now + 14 days` to using fixed `departure_date` from subscription config, ensuring price tracking matches actual travel dates
- **Monitor roundtrip support**: All 4 monitor clients (Amadeus, Skyscanner, Kiwi, Google Flights) now support roundtrip search via optional `return_date` parameter
- **Subscription defaults**: Bug Fare Alert and Deal Digest default to roundtrip; Price Drop Alert supports user-configured oneway/roundtrip

### Added

- **Subscription config fields**: `departure_date`, `return_date`, `trip_type`, `date_flexibility` in subscription JSONB config with backend validation
- **Expired subscription cleanup**: Subscriptions with `departure_date < today` are auto-deactivated by the cleanup task
- **Price history date filters**: `GET /price-history` now supports `departure_date` and `return_date` query parameters
- **Frontend subscription form**: Date pickers for departure/return dates, trip type selector (oneway/roundtrip), date flexibility selector
- **Frontend monitor enhancements**: RouteSelector and PriceTrendChart display departure/return date info
- **i18n**: New subscription field keys added across all 12 locale files

## [0.5.0] - 2026-03-18

### Added

- **Price monitoring dashboard**: New `/monitor` page with price trend visualization, subscription overview, and notification history
- **Price history API**: `GET /api/v1/price-history` endpoint returning price history for subscribed routes (JWT auth, origin/destination/days params)
- **Notification logs API**: `GET /api/v1/subscriptions/notifications` endpoint returning user's notification history
- **Recharts integration**: Line chart with per-source colored lines for price trend visualization
- **Monitor components**: RouteSelector, PriceTrendChart, SubscriptionOverview, NotificationHistory
- **Monitor store**: Zustand store (`monitor.ts`) + `useMonitor` hook for price history and notification state
- **Navigation**: "Monitor" added as top-level nav link in Header
- **i18n**: All 12 locale files updated with `monitor` namespace (~18 keys each)

## [0.4.0] - 2026-03-18

### Added

- **Frontend i18n**: next-intl integration with `[locale]` App Router routing, `localePrefix: "as-needed"` (zh-TW default, `/en/*` for English)
- **Translation files**: zh-TW + en message files (~200 keys each) covering all pages and components
- **String extraction**: All hardcoded UI strings replaced with `useTranslations()` calls across 8 pages and 7 components
- **LanguageSwitcher**: Toggle button in Header and Preferences page for locale switching
- **Backend locale middleware**: Accept-Language header parsing with `request.state.locale` injection
- **Backend error i18n**: `t(key, locale)` translation function with dotted key support, zh-TW + en error messages (~30 keys)
- **AI agent localization**: `BaseAgent` accepts `locale` parameter, system prompts append language instruction (6 agents)
- **Email template localization**: 4 templates × 2 languages = 8 locale-suffixed templates
- **User language preference**: `preferred_language` column in user_preferences + Alembic migration + API CRUD

## [0.3.0] - 2026-03-17

### Added

- **Hotel search integration**: Skyscanner + Kiwi hotel APIs as 2 search sources, parallel execution with unified normalizer and deduplication
- **Hotel autocomplete**: Location name → API-specific IDs with 7-day Redis cache
- **Hotel normalizer**: Source-specific raw data → unified HotelResult (17 fields), dedup by name + lowest price
- **Hotel comparison**: Cache-based `POST /compare/hotels` endpoint with cheapest/best-rated picks
- **Google Flights**: 4th flight search source via RapidAPI (one-way + roundtrip), booking details, price graph
- **Frontend hotel form**: Destination, check-in/check-out, guests, rooms fields in SearchForm
- **Agent hotel support**: SearchAgent and PriceAgent wired to multi-source hotel search
- **Frontend component tests**: HotelCard (19), SearchForm (12), Header (10), CompareTable (6) — 49 new tests
- **Email validation**: DNS/MX deliverability check via `email-validator` in add-email endpoint

### Fixed

- Subscription tests sending real SMTP emails to `example.com` (added auto-mock + `ENV=test` guard)
- mypy type error in Skyscanner hotel image extraction (`Any | None` → `str`)

## [0.2.0] - 2026-03-13

### Added

- **Subscription management UI**: Full frontend page at `/settings/subscriptions` — add/delete emails, create/toggle/delete subscriptions, email verification status display
- **User preferences page**: `/settings/preferences` — home airports, preferred/excluded airlines, alliance and cabin class selection, max stops
- **User dropdown menu**: Replaced static nav with dropdown (Subscriptions, Preferences, Sign out) with click-outside-to-close
- **Backend email endpoints**: `GET /subscriptions/emails` and `DELETE /subscriptions/emails/{id}` for frontend integration
- **Frontend Zustand stores**: `subscription.ts` and `preferences.ts` with full CRUD actions
- **Frontend hooks**: `useSubscription` and `usePreferences` with auto-fetch on mount
- **Monitor tasks implemented**: `price_scan`, `deal_digest`, `cleanup` — fully functional with route filtering, user preference filtering, and anomaly detection
- **Monitor notifier**: Email sending with trigger conditions (bug fare, price drop thresholds)
- **Subscription email verification**: Wired `SubscriptionService` to `EmailService` for real verification emails
- **Compare flow improvements**: Zustand stores, dark mode badges, roundtrip compare label fix, 429 backoff for RapidAPI
- **Search persistence**: localStorage persistence for search form fields
- **Documentation**: `docs/PRD.md` (professional Product Requirements Document), `docs/ARCHITECTURE.md` (Technical Architecture Document with ADRs)

### Changed

- Moved `PRD.md` and `ARCHITECTURE.md` into `docs/` folder
- Updated all references in `CLAUDE.md`, `.claude/commands/bug.md`, `.claude/commands/review.md`

### Fixed

- 429 backoff handling for RapidAPI rate limits
- `SubscriptionType` enum values for PostgreSQL compatibility
- Ruff import sorting errors in CI
- 30 mypy type errors
- pytest cache root-owned file conflicts (redirect to `/tmp`)
- Amadeus API mocking in CI tests

## [0.1.0] - 2026-03-03

### Added

- **Multi-agent AI system**: CoordinatorAgent + 5 specialist agents (Search, Price, Recommendation, Itinerary, Budget) using Anthropic Claude tool-use pattern
- **Multi-source flight search**: Amadeus + Skyscanner + Kiwi via RapidAPI, parallel execution with unified normalizer
- **Currency conversion**: Auto-detect user currency from IP (ip-api.com), exchange rates from open.er-api.com (Redis-cached 6h), Amadeus EUR prices auto-converted
- **Google OAuth 2.0**: Login via Google, JWT access/refresh tokens, Basic/Premium user tiers
- **Flight comparison**: Cross-source price comparison with unified `/compare` endpoint
- **Direct mode** (Premium): Best non-stop flight recommendations with quality scoring
- **Adventure mode**: Cheapest destinations from origin, explore anywhere
- **Trip management**: Full CRUD for trips with flight/hotel/activity/itinerary associations
- **AI chat**: SSE streaming chat via CoordinatorAgent, multi-turn conversation support
- **Subscription system**: Bug fare alerts, price drop alerts, deal digests with email verification
- **Price monitoring daemon**: APScheduler-based background service with anomaly detection (Bug Fare algorithm)
- **Frontend**: Next.js 15 + React 19 pages (landing, search, compare, trip, chat, auth callback), Zustand stores, Tailwind CSS
- **Infrastructure**: Docker Compose (5 services), multi-stage Dockerfiles, CI/CD (GitHub Actions), Railway deployment config
- **Database**: PostgreSQL 16 with 11 SQLAlchemy models, Alembic migrations, Redis 7 cache
- **Testing**: 105 backend tests + 10 monitor tests passing
- **Developer tooling**: Claude Code commands (`/bug`, `/review`, `/test`, `/commit`), token efficiency strategy, checkpoint validation process

### Known Limitations

- Hotel search methods are stubs (returning empty)
- Frontend unit tests and E2E tests not yet written
- Agent layer not yet integrated with SearchService (deprioritized)
