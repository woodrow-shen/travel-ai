import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from app.clients.google_flights_client import GoogleFlightsClient
from app.clients.kiwi_client import KiwiClient
from app.clients.normalizer import (
    deduplicate_flights,
    deduplicate_hotels,
    normalize_google_flights_flight,
    normalize_kiwi_flight,
    normalize_kiwi_hotel,
)
from app.clients.rapidapi_base import raise_if_quota_exhausted
from app.models.user import User
from app.schemas.search import (
    AdventureDestination,
    AdventureSearchRequest,
    AdventureSearchResponse,
    DirectFlightRecommendation,
    DirectSearchRequest,
    DirectSearchResponse,
    FlightResult,
    FlightSearchRequest,
    FlightSegment,
    HotelResult,
    HotelSearchRequest,
    PriceInfo,
    SearchResponse,
    normalized_dict_to_flight_result,
    normalized_dict_to_hotel_result,
)

logger = logging.getLogger(__name__)

_CACHE_TTL = 1800  # 30 minutes


class SearchService:
    def __init__(self):
        # Flight sources: Google Flights (primary) + Kiwi. Kiwi also serves hotels
        # and deals. Amadeus (shut down 2026-07) and Skyscanner were removed in 0.7.0.
        self.kiwi = KiwiClient()
        self.google_flights = GoogleFlightsClient()

    async def _fetch_normalized_flights(
        self,
        origin: str,
        destination: str,
        departure_date: str,
        return_date: str | None,
        passengers: int,
        currency: str,
        max_stops: int | None = None,
    ) -> list[dict]:
        """Query all flight sources in parallel and return normalized dicts.

        A failing source is logged and skipped. ``max_stops`` is applied here,
        after normalization, because the sources do not filter by stops.
        """
        gathered: Any = await asyncio.gather(
            self.google_flights.search_flights(
                origin=origin,
                destination=destination,
                departure_date=departure_date,
                return_date=return_date,
                adults=passengers,
                currency=currency,
            ),
            self.kiwi.search_flights(
                origin_sky_id=origin,
                destination_sky_id=destination,
                departure_date=departure_date,
                return_date=return_date,
                adults=passengers,
                currency=currency,
                # Kiwi: 0 = direct only, 2 = up to two stops (its maximum)
                stops=min(max_stops, 2) if max_stops is not None else 2,
            ),
            return_exceptions=True,
        )
        gf_raw, kiwi_raw = gathered

        normalized: list[dict] = []
        sources: list[tuple[str, Any, Any]] = [
            ("Google Flights", gf_raw, normalize_google_flights_flight),
            ("Kiwi", kiwi_raw, normalize_kiwi_flight),
        ]
        for label, raw, normalize in sources:
            if isinstance(raw, BaseException):
                logger.warning("%s search failed: %s", label, raw)
                continue
            for itin in raw or []:
                try:
                    normalized.append(normalize(itin, currency=currency))
                except Exception:
                    logger.debug("Failed to normalize %s offer", label, exc_info=True)

        raise_if_quota_exhausted(normalized, self.google_flights, self.kiwi)
        if max_stops is not None:
            normalized = [d for d in normalized if d.get("stops", 0) <= max_stops]
        return normalized

    async def search_flights(
        self, request: FlightSearchRequest, user: User
    ) -> SearchResponse:
        origin = request.origin.upper()
        destination = request.destination.upper()
        currency = request.currency or "TWD"

        normalized = await self._fetch_normalized_flights(
            origin=origin,
            destination=destination,
            departure_date=str(request.date_from),
            return_date=str(request.date_to) if request.date_to else None,
            passengers=request.passengers,
            currency=currency,
            max_stops=request.max_stops,
        )

        # Deduplicate and convert to FlightResult
        deduped = deduplicate_flights(normalized)
        now_iso = datetime.now(tz=UTC).isoformat()
        results = [normalized_dict_to_flight_result(d) for d in deduped]

        # Sort by price
        results.sort(key=lambda f: f.price)

        # Cache each flight in Redis for compare
        await self._cache_flights(results, normalized, now_iso)

        search_id = uuid.uuid4().hex[:16]
        return SearchResponse(
            search_id=search_id,
            type="flight",
            flights=results,
            total_results=len(results),
            search_params={
                "origin": origin,
                "destination": destination,
                "date_from": str(request.date_from),
                "date_to": str(request.date_to) if request.date_to else None,
                "passengers": request.passengers,
            },
            created_at=now_iso,
        )

    async def search_hotels(
        self, request: HotelSearchRequest, user: User
    ) -> SearchResponse:
        location = request.location
        checkin = str(request.check_in)
        checkout = str(request.check_out)
        currency = "TWD"
        now_iso = datetime.now(tz=UTC).isoformat()
        search_id = uuid.uuid4().hex[:16]
        search_params = {
            "location": location,
            "check_in": checkin,
            "check_out": checkout,
            "guests": request.guests,
        }

        # Step 1: Resolve location to coordinates (Kiwi /stays/autocomplete is broken)
        coords = await self._geocode_hotel_location(location)
        raw: list[dict] = []
        if coords is None:
            logger.warning("Could not geocode hotel location %r", location)
        else:
            # Step 2: Search stays around that point
            try:
                raw = await self.kiwi.search_hotels_by_coordinates(
                    coords[0],
                    coords[1],
                    checkin,
                    checkout,
                        adults=request.guests,
                    currency=currency,
                )
            except Exception as exc:
                logger.warning("Kiwi hotel search failed: %s", exc)

        # Step 3: Normalize
        normalized: list[dict] = []
        for hotel in raw:
            try:
                normalized.append(
                    normalize_kiwi_hotel(
                        hotel, currency=currency, checkin=checkin, checkout=checkout,
                        adults=request.guests,
                    )
                )
            except Exception:
                logger.debug("Failed to normalize Kiwi hotel", exc_info=True)

        raise_if_quota_exhausted(normalized, self.kiwi)

        # Step 4: Deduplicate, convert, sort
        deduped = deduplicate_hotels(normalized)
        results = [normalized_dict_to_hotel_result(d) for d in deduped]
        results.sort(key=lambda h: h.price_per_night)

        # Step 5: Cache for compare
        await self._cache_hotels(results, normalized, now_iso)

        return SearchResponse(
            search_id=search_id,
            type="hotel",
            hotels=results,
            total_results=len(results),
            search_params=search_params,
            created_at=now_iso,
        )

    async def _geocode_hotel_location(self, location: str) -> tuple[float, float] | None:
        """Resolve a location name to (lat, lng) via Kiwi, cached in Redis for 7 days."""
        cache_key = f"hotel_geo:kiwi:{location.lower().strip()}"
        try:
            from app.db.redis import redis_client

            cached = await redis_client.get(cache_key)
            if cached:
                lat, lng = json.loads(cached)
                return float(lat), float(lng)
        except Exception:
            pass

        coords = await self.kiwi.geocode(location)
        if coords is not None:
            try:
                from app.db.redis import redis_client

                await redis_client.setex(cache_key, 604800, json.dumps(list(coords)))
            except Exception:
                pass
        return coords

    async def _cache_hotels(
        self,
        results: list[HotelResult],
        normalized: list[dict],
        fetched_at: str,
    ) -> None:
        """Cache hotel data in Redis for compare lookups."""
        try:
            from app.db.redis import redis_client

            pipe = redis_client.pipeline()
            for hotel in results:
                cache_data = {
                    "hotel": hotel.model_dump(mode="json"),
                    "fetched_at": fetched_at,
                }
                pipe.setex(
                    f"hotel:{hotel.id}", _CACHE_TTL, json.dumps(cache_data)
                )
            await pipe.execute()
        except Exception:
            logger.debug("Redis hotel cache write failed", exc_info=True)

    async def search_direct(
        self, request: DirectSearchRequest, user: User
    ) -> DirectSearchResponse:
        normalized = await self._fetch_normalized_flights(
            origin=request.origin.upper(),
            destination=request.destination.upper(),
            departure_date=str(request.date_from),
            return_date=str(request.date_to),
            passengers=request.passengers,
            currency="TWD",
            max_stops=0,
        )
        flights = [normalized_dict_to_flight_result(d) for d in deduplicate_flights(normalized)]

        # Score and rank direct flights
        recommendations: list[DirectFlightRecommendation] = []
        for flight in flights:
            score = self._score_direct_flight(flight, user)
            recommendations.append(
                DirectFlightRecommendation(
                    rank=0,
                    score=score,
                    flight=flight,
                    reasons=self._get_score_reasons(flight, user),
                    price=PriceInfo(amount=flight.price, currency=flight.currency),
                )
            )

        recommendations.sort(key=lambda r: r.score, reverse=True)
        for i, rec in enumerate(recommendations):
            rec.rank = i + 1

        return DirectSearchResponse(
            recommendations=recommendations[:10],
            total_direct_flights=len(recommendations),
        )

    async def search_adventure(
        self, request: AdventureSearchRequest, user: User
    ) -> AdventureSearchResponse:
        """Cheapest destinations from an origin, via Kiwi /deals/search.

        Kiwi picks its own travel dates, so deals departing before
        ``date_from`` are dropped rather than queried for.
        """
        origin = request.origin.upper()
        try:
            deals = await self.kiwi.search_deals(query=origin)
        except Exception as exc:
            logger.warning("Kiwi deals search failed: %s", exc)
            deals = []
        raise_if_quota_exhausted(deals, self.kiwi)

        seen_airports: set[str] = set()
        adventures: list[AdventureDestination] = []

        for deal in deals:
            dest = deal.get("destination") or {}
            airport = dest.get("code") or dest.get("legacyId") or ""
            if not airport or airport in seen_airports:
                continue

            departure = (deal.get("departureDate") or "")[:10]
            if departure and departure < str(request.date_from):
                continue

            try:
                price_amount = float((deal.get("price") or {}).get("amount") or 0)
            except (TypeError, ValueError):
                continue
            if price_amount <= 0:
                continue
            seen_airports.add(airport)

            city = dest.get("city") or {}
            price = PriceInfo(amount=price_amount, currency="TWD")

            # Build a stub FlightResult for adventure destinations
            stub_segment = FlightSegment(
                airline="",
                flight_number="",
                departure_airport=origin,
                arrival_airport=airport,
                departure_time=deal.get("departureDate") or "",
                arrival_time="",
                duration_minutes=0,
            )
            best_flight = FlightResult(
                id=uuid.uuid4().hex[:12],
                provider="kiwi",
                price=price_amount,
                currency="TWD",
                outbound_segments=[stub_segment],
                total_duration_minutes=0,
                stops=0,
            )

            adventures.append(
                AdventureDestination(
                    rank=0,
                    destination={
                        "city": city.get("name", ""),
                        "airport": airport,
                        "country": (city.get("country") or {}).get("name", ""),
                    },
                    best_flight=best_flight,
                    price=price,
                    tags=self._get_adventure_tags_from_price(price),
                )
            )

        adventures.sort(key=lambda a: a.price.amount)
        for i, adv in enumerate(adventures[:10]):
            adv.rank = i + 1

        coverage = f"Searched {len(seen_airports)}+ destinations"
        return AdventureSearchResponse(
            adventures=adventures[:10],
            search_coverage=coverage,
            origin=request.origin,
        )

    async def _cache_flights(
        self,
        results: list[FlightResult],
        normalized: list[dict],
        fetched_at: str,
    ) -> None:
        """Cache flight data in Redis for compare lookups. Gracefully skip on failure."""
        try:
            from app.db.redis import redis_client

            # Build a mapping of flight_id -> list of normalized dicts (all sources)
            id_to_dicts: dict[str, list[dict]] = {}
            for d in normalized:
                from app.schemas.search import _stable_flight_id

                fid = _stable_flight_id(d.get("flight_number", ""), d.get("departure_time", ""))
                id_to_dicts.setdefault(fid, []).append(d)

            pipe = redis_client.pipeline()
            for flight in results:
                cache_data = {
                    "flight": flight.model_dump(mode="json"),
                    "sources": id_to_dicts.get(flight.id, []),
                    "fetched_at": fetched_at,
                }
                pipe.setex(f"flight:{flight.id}", _CACHE_TTL, json.dumps(cache_data))
            await pipe.execute()
        except Exception:
            logger.debug("Redis cache write failed, skipping", exc_info=True)

    def _score_direct_flight(self, flight: FlightResult, user: User) -> int:
        score = 50

        # Parse hour from first segment departure_time (ISO 8601 string)
        dep_time = ""
        if flight.outbound_segments:
            dep_time = flight.outbound_segments[0].departure_time
        hour = self._parse_hour(dep_time)

        if hour is not None:
            if 8 <= hour <= 14:
                score += 20
            elif 14 < hour <= 20:
                score += 10

        if flight.total_duration_minutes:
            if flight.total_duration_minutes < 180:
                score += 15
            elif flight.total_duration_minutes < 300:
                score += 10

        if flight.price > 0:
            if flight.price < 10000:
                score += 10
            elif flight.price < 20000:
                score += 5

        return min(score, 100)

    def _get_score_reasons(self, flight: FlightResult, user: User) -> list[str]:
        reasons = []
        dep_time = ""
        if flight.outbound_segments:
            dep_time = flight.outbound_segments[0].departure_time
        hour = self._parse_hour(dep_time)

        if hour is not None:
            if 8 <= hour <= 14:
                reasons.append("Morning departure")
            elif 14 < hour <= 20:
                reasons.append("Afternoon departure")

        if flight.total_duration_minutes and flight.total_duration_minutes < 180:
            reasons.append("Short flight time")

        if flight.stops == 0:
            reasons.append("Direct flight")

        return reasons

    @staticmethod
    def _parse_hour(iso_str: str) -> int | None:
        """Extract hour from ISO 8601 datetime string."""
        if not iso_str or "T" not in iso_str:
            return None
        try:
            time_part = iso_str.split("T")[1]
            return int(time_part[:2])
        except (IndexError, ValueError):
            return None

    def _get_adventure_tags_from_price(self, price: PriceInfo) -> list[str]:
        tags = []
        if price.amount < 5000:
            tags.append("Budget")
        return tags
