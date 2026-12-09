import asyncio
import json
import logging
from typing import Any

from app.clients.google_flights_client import GoogleFlightsClient
from app.clients.kiwi_client import KiwiClient
from app.clients.normalizer import (
    deduplicate_flights,
    normalize_google_flights_flight,
    normalize_kiwi_flight,
)
from app.clients.rapidapi_base import raise_if_quota_exhausted
from app.models.user import User
from app.schemas.compare import (
    CompareResult,
    FlightCompareRequest,
    FlightCompareResponse,
    HotelCompareRequest,
    HotelCompareResponse,
    PricePoint,
    UnifiedCompareRequest,
)
from app.schemas.search import HotelResult, normalized_dict_to_flight_result

logger = logging.getLogger(__name__)


class PriceService:
    def __init__(self):
        # Flight sources: Google Flights + Kiwi (Amadeus/Skyscanner removed in 0.7.0)
        self.kiwi = KiwiClient()
        self.google_flights = GoogleFlightsClient()

    async def unified_compare(
        self, request: UnifiedCompareRequest, user: User
    ) -> list[CompareResult]:
        """Compare items by reading cached data from Redis."""
        results: list[CompareResult] = []

        try:
            from app.db.redis import redis_client

            for item_id in request.item_ids:
                cache_key = f"{request.item_type}:{item_id}"
                raw = await redis_client.get(cache_key)
                if not raw:
                    continue

                data = json.loads(raw)
                sources: list[dict] = data.get("sources", [])
                flight_data: dict = data.get("flight", {})
                fetched_at: str = data.get("fetched_at", "")

                # Build label from cached flight data
                out_segs = flight_data.get("outbound_segments", [])
                ret_segs = flight_data.get("return_segments") or []
                first_out = out_segs[0] if out_segs else {}
                last_out = out_segs[-1] if out_segs else {}

                out_stops = flight_data.get("stops", max(len(out_segs) - 1, 0))
                out_suffix = "s" if out_stops > 1 else ""
                out_stop_label = "direct" if out_stops == 0 else f"{out_stops} stop{out_suffix}"

                label = (
                    f"{first_out.get('airline', '')} "
                    f"{first_out.get('departure_airport', '')} → "
                    f"{last_out.get('arrival_airport', '')} ({out_stop_label})"
                ).strip()

                if ret_segs:
                    first_ret = ret_segs[0]
                    last_ret = ret_segs[-1]
                    ret_stops = max(len(ret_segs) - 1, 0)
                    ret_suffix = "s" if ret_stops > 1 else ""
                    ret_stop_label = "direct" if ret_stops == 0 else f"{ret_stops} stop{ret_suffix}"
                    label += (
                        f" / {first_ret.get('airline', '')} "
                        f"{first_ret.get('departure_airport', '')} → "
                        f"{last_ret.get('arrival_airport', '')} ({ret_stop_label})"
                    ).rstrip()

                # Build price points from all source dicts
                prices: list[PricePoint] = []
                for src in sources:
                    prices.append(
                        PricePoint(
                            provider=src.get("source", ""),
                            price=float(src.get("price", 0)),
                            currency=src.get("currency", "TWD"),
                            url=src.get("booking_url") or None,
                            fetched_at=fetched_at,
                        )
                    )

                if not prices:
                    continue

                price_values = [p.price for p in prices]
                results.append(
                    CompareResult(
                        item_id=item_id,
                        item_type=request.item_type,
                        label=label,
                        prices=prices,
                        lowest_price=min(price_values),
                        highest_price=max(price_values),
                        average_price=sum(price_values) / len(price_values),
                    )
                )
        except Exception:
            logger.warning("unified_compare Redis read failed", exc_info=True)

        return results

    async def compare_flights(
        self, request: FlightCompareRequest, user: User
    ) -> FlightCompareResponse:
        departure_date = str(request.date_from)
        return_date = str(request.date_to) if request.date_to else None

        currency = "TWD"

        # Multi-source parallel search; a failing source is skipped
        gathered: Any = await asyncio.gather(
            self.google_flights.search_flights(
                origin=request.origin,
                destination=request.destination,
                departure_date=departure_date,
                return_date=return_date,
                adults=request.passengers,
                currency=currency,
            ),
            self.kiwi.search_flights(
                origin_sky_id=request.origin,
                destination_sky_id=request.destination,
                departure_date=departure_date,
                return_date=return_date,
                adults=request.passengers,
            ),
            return_exceptions=True,
        )
        gf_raw, kiwi_raw = gathered

        normalized: list[dict] = []
        sources: list[str] = []
        source_specs: list[tuple[str, Any, Any]] = [
            ("google_flights", gf_raw, normalize_google_flights_flight),
            ("kiwi", kiwi_raw, normalize_kiwi_flight),
        ]
        for label, raw, normalize in source_specs:
            if isinstance(raw, BaseException):
                logger.warning("%s compare search failed: %s", label, raw)
                continue
            if not raw:
                continue
            sources.append(label)
            for itin in raw:
                try:
                    normalized.append(normalize(itin, currency=currency))
                except Exception:
                    logger.debug("Failed to normalize %s compare offer", label, exc_info=True)

        raise_if_quota_exhausted(normalized, self.google_flights, self.kiwi)
        deduped = deduplicate_flights(normalized)
        results = [normalized_dict_to_flight_result(d) for d in deduped]

        # Sort by price
        results.sort(key=lambda f: f.price)

        cheapest = results[0] if results else None
        fastest = min(
            (f for f in results if f.total_duration_minutes),
            key=lambda f: f.total_duration_minutes,
            default=None,
        )

        return FlightCompareResponse(
            results=results,
            sources=sources,
            cheapest=cheapest,
            fastest=fastest,
        )

    async def compare_hotels(
        self, request: HotelCompareRequest, user: User
    ) -> HotelCompareResponse:
        """Compare hotels across sources using cached search results."""
        try:
            from app.db.redis import redis_client

            keys = await redis_client.keys("hotel:*")
            results: list[HotelResult] = []
            sources: set[str] = set()

            for key in keys:
                raw = await redis_client.get(key)
                if not raw:
                    continue
                data = json.loads(raw)
                hotel_data = data.get("hotel", {})
                hotel = HotelResult(**hotel_data)
                results.append(hotel)
                if hotel.provider:
                    sources.add(hotel.provider)

            cheapest = min(results, key=lambda h: h.price_per_night) if results else None
            best_rated = max(
                (h for h in results if h.user_rating is not None),
                key=lambda h: h.user_rating or 0,
                default=None,
            )

            return HotelCompareResponse(
                results=results,
                sources=sorted(sources),
                cheapest=cheapest,
                best_rated=best_rated,
            )
        except Exception:
            logger.debug("Hotel compare failed", exc_info=True)
            return HotelCompareResponse(results=[], sources=[])
