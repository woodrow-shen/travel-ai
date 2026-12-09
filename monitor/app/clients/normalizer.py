"""Lightweight price extraction helpers for monitor price scanning."""

import logging

logger = logging.getLogger(__name__)


def extract_google_flights_price(itinerary: dict) -> dict | None:
    """Extract price info from a Google Flights Data itinerary.

    Google Flights Data API returns flat flight objects with
    ``price``, ``airlineCode``, ``departureDate``, ``stops``.
    """
    try:
        price = itinerary.get("price")
        if price is None or price <= 0:
            return None

        airline = itinerary.get("airlineCode")
        departure = itinerary.get("departureDate", "")[:10]
        stop_count = itinerary.get("stops", 0)

        return {
            "price": float(price),
            "currency": "TWD",
            "airline": airline,
            "stops": stop_count,
            "departure_date": departure,
        }
    except (IndexError, KeyError, TypeError, ValueError):
        logger.debug("Failed to extract Google Flights price", exc_info=True)
        return None


def extract_kiwi_price(itinerary: dict) -> dict | None:
    """Extract price info from a Kiwi itinerary.

    Real responses: ``price.amount`` is a string in the requested currency
    (TWD); one-way itineraries have ``sector``, return itineraries have
    ``outbound``/``inbound``. Stops and departure date come from the outbound.
    """
    try:
        amount = float((itinerary.get("price") or {}).get("amount") or 0)
        if amount <= 0:
            return None

        sector = itinerary.get("sector") or itinerary.get("outbound") or {}
        segments = [w.get("segment") or {} for w in sector.get("sectorSegments") or []]
        first = segments[0] if segments else {}
        airline = (first.get("carrier") or {}).get("code") or None
        departure = ((first.get("source") or {}).get("localTime") or "")[:10]

        return {
            "price": amount,
            "currency": "TWD",
            "airline": airline,
            "stops": max(len(segments) - 1, 0),
            "departure_date": departure,
        }
    except (AttributeError, TypeError, ValueError):
        logger.debug("Failed to extract Kiwi price", exc_info=True)
        return None
