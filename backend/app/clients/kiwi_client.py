import logging

from app.clients.rapidapi_base import RapidAPIBaseClient
from app.config import settings

logger = logging.getLogger(__name__)


class KiwiClient(RapidAPIBaseClient):
    """Client for Kiwi (Flights Scraper Real-Time) API via RapidAPI."""

    def __init__(self):
        super().__init__(
            f"https://{settings.RAPIDAPI_KIWI_HOST}",
            settings.RAPIDAPI_KIWI_HOST,
        )

    async def autocomplete(self, query: str) -> list[dict]:
        data = await self._get("/flights/auto-complete", {"query": query})
        edges = (
            data.get("data", {})
            .get("metadata", {})
            .get("firstResultStations", {})
            .get("edges", [])
        )
        return [edge.get("node", {}) for edge in edges]

    async def search_flights(
        self,
        origin_sky_id: str,
        destination_sky_id: str,
        departure_date: str,
        return_date: str | None = None,
        adults: int = 1,
        cabin_class: str = "ECONOMY",
        currency: str = "TWD",
        market: str = "TW",
        locale: str = "zh-TW",
        limit: int = 20,
        stops: int = 0,
    ) -> list[dict]:
        params: dict = {
            "originSkyId": origin_sky_id,
            "destinationSkyId": destination_sky_id,
            "adults": adults,
            "cabinClass": cabin_class,
            "currency": currency,
            "market": market,
            "locale": locale,
            "limit": limit,
            "stops": stops,
        }

        if return_date:
            params["departureDate"] = departure_date
            params["returnDate"] = return_date
            endpoint = "/flights/search-return"
        else:
            params["departureDate"] = departure_date
            endpoint = "/flights/search-oneway"

        data = await self._get(endpoint, params)
        if not data.get("status"):
            return []
        return data.get("data", {}).get("itineraries", [])

    async def search_deals(
        self,
        query: str,
        currency: str = "TWD",
        market: str = "TW",
        locale: str = "zh-TW",
    ) -> list[dict]:
        params = {
            "query": query,
            "currency": currency,
            "market": market,
            "locale": locale,
        }
        data = await self._get("/deals/search", params)
        if not data.get("status"):
            return []
        return data.get("data", {}).get("itineraries", [])

    async def price_trends(
        self,
        origin_sky_id: str,
        destination_sky_id: str,
        currency: str = "TWD",
        market: str = "TW",
        locale: str = "zh-TW",
    ) -> dict:
        params = {
            "originSkyId": origin_sky_id,
            "destinationSkyId": destination_sky_id,
            "currency": currency,
            "market": market,
            "locale": locale,
        }
        data = await self._get("/flights/price-trends", params)
        if not data.get("status"):
            return {}
        return data.get("data", {})

    async def geocode(self, query: str) -> tuple[float, float] | None:
        """Resolve a place name to (lat, lng) via the flights auto-complete endpoint.

        Used for hotel search because /stays/autocomplete returns HTTP 500 for every
        query (verified 2026-12-09). The first match carries a ``gps`` object.
        """
        data = await self._get("/flights/auto-complete", {"query": query})
        edges = (data.get("data") or {}).get("edges") or []
        for edge in edges:
            place = edge.get("node", edge) if isinstance(edge, dict) else {}
            gps = place.get("gps") or {}
            lat, lng = gps.get("lat"), gps.get("lng")
            if lat is not None and lng is not None:
                return float(lat), float(lng)
        return None

    async def search_hotels_by_coordinates(
        self,
        latitude: float,
        longitude: float,
        checkin: str,
        checkout: str,
        adults: int = 1,
        currency: str = "TWD",
        sort: str = "popularity",
    ) -> list[dict]:
        """Search stays around a point. Returns raw ``data.results`` entries.

        The API only honours ``checkin_date``/``checkout_date``/``currency_code``;
        ``checkin``/``currency`` are silently ignored (prices then come back in the
        local currency for default dates).
        """
        params = {
            "latitude": latitude,
            "longitude": longitude,
            "checkin_date": checkin,
            "checkout_date": checkout,
            "adults": adults,
            "currency_code": currency,
            "sort": sort,
        }
        data = await self._get("/stays/search/by-coordinates", params)
        inner = data.get("data") or {}
        return inner.get("results", []) if isinstance(inner, dict) else []
