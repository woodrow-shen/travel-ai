import asyncio
import logging
from datetime import datetime
from typing import Any

from app.agents.base import BaseAgent
from app.agents.tools.flight_tools import FLIGHT_TOOLS
from app.agents.tools.hotel_tools import HOTEL_TOOLS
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

logger = logging.getLogger(__name__)

GATEWAY_HUBS = {
    "JP": {"hubs": ["NRT", "HND", "KIX", "NGO"], "name": "Japan"},
    "KR": {"hubs": ["ICN", "GMP"], "name": "South Korea"},
    "TH": {"hubs": ["BKK", "DMK"], "name": "Thailand"},
    "ID": {"hubs": ["CGK"], "name": "Indonesia"},
}

AIRPORT_COUNTRY = {
    "FKS": "JP", "CTS": "JP", "SDJ": "JP", "OKA": "JP", "KMQ": "JP",
    "HIJ": "JP", "FUK": "JP", "KOJ": "JP", "NGS": "JP", "OIT": "JP",
    "MYJ": "JP", "TAK": "JP", "KMI": "JP", "AOJ": "JP", "AXT": "JP",
    "PUS": "KR", "CJU": "KR", "TAE": "KR",
    "CNX": "TH", "HKT": "TH", "USM": "TH", "KBV": "TH",
    "DPS": "ID", "JOG": "ID", "SUB": "ID",
}

FOREIGNER_DISCOUNTS = {
    "JP": {
        "NH": {"name": "Experience JAPAN Fare", "price": 5500, "currency": "JPY"},
        "JL": {"name": "Japan Explorer Pass", "price": 5500, "currency": "JPY"},
    },
}


class SearchAgent(BaseAgent):
    def __init__(self, locale: str = "zh-TW"):
        super().__init__(locale=locale)
        # Google Flights (primary) + Kiwi; Kiwi also serves hotels
        self.kiwi = KiwiClient()
        self.google_flights = GoogleFlightsClient()

    @property
    def name(self) -> str:
        return "search"

    @property
    def system_prompt(self) -> str:
        return (
            "You are a travel search specialist. Your job is to search for flights and hotels "
            "based on user requirements. Use the available tools to find options. "
            "When searching for destinations without direct international "
            "flights, use multi-segment search: find gateway hubs, search "
            "international + domestic segments, and combine them. For Japan "
            "domestic flights, always check for foreigner discount fares "
            "(ANA Experience JAPAN Fare ~\u00a55,500, "
            "JAL Japan Explorer Pass ~\u00a55,500)."
            + self.locale_instruction
        )

    @property
    def tools(self) -> list[dict]:
        return FLIGHT_TOOLS + HOTEL_TOOLS

    async def execute_tool(self, tool_name: str, tool_input: dict) -> Any:
        if tool_name == "search_flights":
            return await self._search_flights(tool_input)
        elif tool_name == "search_hotels":
            return await self._search_hotels(tool_input)
        elif tool_name == "search_domestic_flights":
            return await self._search_domestic_flights(tool_input)
        elif tool_name == "resolve_gateway_hubs":
            return await self._resolve_gateway_hubs(tool_input)
        elif tool_name == "combine_segments":
            return await self._combine_segments(tool_input)
        return {"error": f"Unknown tool: {tool_name}"}

    async def _search_flights(self, params: dict) -> dict:
        origin = params["origin"]
        destination = params["destination"]
        departure_date = params["date_from"]
        return_date = params.get("date_to")
        passengers = params.get("passengers", 1)
        max_stops = params.get("max_stops")

        # Multi-source parallel search; a failing source is skipped
        gathered: Any = await asyncio.gather(
            self.google_flights.search_flights(
                origin=origin,
                destination=destination,
                departure_date=departure_date,
                return_date=return_date,
                adults=passengers,
            ),
            self.kiwi.search_flights(
                origin_sky_id=origin,
                destination_sky_id=destination,
                departure_date=departure_date,
                return_date=return_date,
                adults=passengers,
            ),
            return_exceptions=True,
        )
        gf_raw, kiwi_raw = gathered

        normalized: list[dict] = []
        sources_used: list[str] = []
        source_specs: list[tuple[str, Any, Any]] = [
            ("google_flights", gf_raw, normalize_google_flights_flight),
            ("kiwi", kiwi_raw, normalize_kiwi_flight),
        ]
        for label, raw, normalize in source_specs:
            if isinstance(raw, BaseException):
                logger.warning("%s search failed: %s", label, raw)
                continue
            if not raw:
                continue
            sources_used.append(label)
            for itin in raw:
                try:
                    normalized.append(normalize(itin))
                except Exception:
                    logger.debug("Normalize %s failed", label, exc_info=True)

        raise_if_quota_exhausted(normalized, self.google_flights, self.kiwi)

        # Sources do not filter by stops; apply it after normalization
        if max_stops is not None:
            normalized = [f for f in normalized if f.get("stops", 0) <= max_stops]

        deduped = deduplicate_flights(normalized)
        deduped.sort(key=lambda f: f.get("price", float("inf")))

        return {
            "flights": deduped,
            "total": len(deduped),
            "sources": sources_used,
        }

    async def _search_hotels(self, params: dict) -> dict:
        location = params.get("location", "")
        checkin = params.get("check_in", "")
        checkout = params.get("check_out", "")
        guests = params.get("guests", 1)
        currency = "TWD"

        # Kiwi /stays/autocomplete is broken (HTTP 500); geocode, then search by coordinates
        coords = await self.kiwi.geocode(location)
        if coords is None:
            raise_if_quota_exhausted([], self.kiwi)
            return {"hotels": [], "total": 0, "sources": []}

        try:
            raw = await self.kiwi.search_hotels_by_coordinates(
                coords[0], coords[1], checkin, checkout, adults=guests, currency=currency,
            )
        except Exception as exc:
            logger.warning("Kiwi hotel search failed: %s", exc)
            return {"hotels": [], "total": 0, "sources": []}

        normalized: list[dict] = []
        for hotel in raw:
            try:
                normalized.append(normalize_kiwi_hotel(
                    hotel, currency=currency, checkin=checkin, checkout=checkout,
                    adults=guests,
                ))
            except Exception:
                logger.debug("Failed to normalize kiwi hotel", exc_info=True)

        raise_if_quota_exhausted(normalized, self.kiwi)
        deduped = deduplicate_hotels(normalized)
        return {"hotels": deduped, "total": len(deduped), "sources": ["kiwi"] if raw else []}

    async def _search_domestic_flights(self, params: dict) -> dict:
        country = params["country"]
        origin = params["origin"]
        destination = params["destination"]
        date = params["date"]

        results = await self.google_flights.search_flights(
            origin=origin,
            destination=destination,
            departure_date=date,
        )
        raise_if_quota_exhausted(results, self.google_flights)

        # Check for foreigner discount availability
        discounts = FOREIGNER_DISCOUNTS.get(country, {})
        flights = []
        for itin in results[:10]:
            try:
                flight = normalize_google_flights_flight(itin)
            except Exception:
                logger.debug("Normalize domestic Google Flights failed", exc_info=True)
                continue
            airline = flight.get("airline", "")
            flight_data: dict[str, Any] = {
                "source": "google_flights",
                "data": flight,
                "airline": airline,
            }
            if airline in discounts:
                flight_data["foreigner_discount"] = discounts[airline]
            flights.append(flight_data)

        return {
            "flights": flights,
            "total": len(flights),
            "foreigner_discounts_available": bool(discounts),
            "available_discounts": discounts,
        }

    async def _resolve_gateway_hubs(self, params: dict) -> dict:
        destination = params["destination"]
        country = AIRPORT_COUNTRY.get(destination)
        if country and country in GATEWAY_HUBS:
            hub_info = GATEWAY_HUBS[country]
            return {
                "destination": destination,
                "country": country,
                "country_name": hub_info["name"],
                "gateway_hubs": hub_info["hubs"],
                "needs_multi_segment": True,
            }
        return {"destination": destination, "needs_multi_segment": False}

    async def _combine_segments(self, params: dict) -> dict:
        international = params.get("international_flights", [])
        domestic = params.get("domestic_flights", [])
        min_layover = params.get("min_layover_minutes", 120)
        max_layover = params.get("max_layover_minutes", 360)

        combinations = []
        for intl in international:
            for dom in domestic:
                # Calculate layover time
                intl_arrival = intl.get("arrival")
                dom_departure = dom.get("departure")

                if intl_arrival and dom_departure:
                    try:
                        arr_time = datetime.fromisoformat(intl_arrival)
                        dep_time = datetime.fromisoformat(dom_departure)
                        layover_mins = (dep_time - arr_time).total_seconds() / 60

                        if min_layover <= layover_mins <= max_layover:
                            intl_price = intl.get("price", 0)
                            dom_price = dom.get("price", 0)
                            combinations.append({
                                "international": intl,
                                "domestic": dom,
                                "layover_minutes": int(layover_mins),
                                "total_price": intl_price + dom_price,
                                "same_airport": intl.get("destination") == dom.get("origin"),
                            })
                    except (ValueError, TypeError):
                        continue

        # Sort: same airport first, then by total price
        combinations.sort(key=lambda c: (not c["same_airport"], c["total_price"]))

        return {"combinations": combinations, "total": len(combinations)}
