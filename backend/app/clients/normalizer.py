"""Normalize flight and hotel data from multiple sources into a common format."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def normalize_kiwi_flight(itinerary: dict, currency: str = "TWD") -> dict:
    """Normalize a Kiwi itinerary into the common flight format."""
    price = int(itinerary.get("price", {}).get("amount", "0"))

    sector = itinerary.get("sector", {})
    duration_seconds = sector.get("duration", 0)
    duration_minutes = duration_seconds // 60

    sector_segments = sector.get("sectorSegments", [])
    first_seg_wrapper = sector_segments[0] if sector_segments else {}
    first_segment = first_seg_wrapper.get("segment", {})

    carrier = first_segment.get("carrier", {})
    airline_code = carrier.get("code", "")
    flight_number = f"{airline_code}{first_segment.get('code', '')}"

    source_info = first_segment.get("source", {})
    dest_info = first_segment.get("destination", {})
    origin_code = source_info.get("station", {}).get("code", "")
    dest_code = dest_info.get("station", {}).get("code", "")

    booking_options = itinerary.get("bookingOptions", [])
    booking_url = ""
    if booking_options:
        edges = booking_options[0].get("edges", [])
        if edges:
            booking_url = edges[0].get("node", {}).get("bookingUrl", "")

    normalized_segments = []
    for seg_wrapper in sector_segments:
        seg = seg_wrapper.get("segment", {})
        seg_carrier = seg.get("carrier", {})
        seg_source = seg.get("source", {})
        seg_dest = seg.get("destination", {})
        normalized_segments.append({
            "airline": seg_carrier.get("code", ""),
            "airline_name": seg_carrier.get("name", ""),
            "flight_number": f"{seg_carrier.get('code', '')}{seg.get('code', '')}",
            "origin": seg_source.get("station", {}).get("code", ""),
            "destination": seg_dest.get("station", {}).get("code", ""),
            "departure_time": seg_source.get("localTime", ""),
            "arrival_time": seg_dest.get("localTime", ""),
            "duration_minutes": seg.get("duration", 0) // 60,
        })

    return {
        "source": "kiwi",
        "price": price,
        "currency": currency,
        "airline": airline_code,
        "airline_name": carrier.get("name", ""),
        "flight_number": flight_number,
        "origin": origin_code,
        "destination": dest_code,
        "departure_time": source_info.get("localTime", ""),
        "arrival_time": dest_info.get("localTime", ""),
        "duration_minutes": duration_minutes,
        "stops": len(sector_segments) - 1,
        "segments": normalized_segments,
        "return_segments": [],  # TODO: parse return leg once Kiwi response structure is verified
        "booking_url": booking_url,
        "bags_info": itinerary.get("bagsInfo"),
        "is_virtual_interlining": itinerary.get("pnrCount", 1) > 1,
    }


def normalize_google_flights_flight(
    itinerary: dict,
    currency: str = "TWD",
) -> dict:
    """Normalize a Google Flights Data itinerary into the common flight format.

    Google Flights Data API (``google-flights-data.p.rapidapi.com``) returns
    flat flight objects with ``airlineCode``, ``departureAirport`` (IATA code),
    ``segments[]`` with ``departureAirportCode``, ``flightNumber``, etc.
    """
    price = itinerary.get("price", 0) or 0

    airline_code = itinerary.get("airlineCode", "")
    airline_name = itinerary.get("airlineName", "")
    origin = itinerary.get("departureAirport", "")
    destination = itinerary.get("arrivalAirport", "")
    total_duration = itinerary.get("durationMinutes", 0)
    stops = itinerary.get("stops", 0)

    segments_raw = itinerary.get("segments", [])
    first_seg = segments_raw[0] if segments_raw else {}

    # Build flight_number: airlineCode + first segment flightNumber
    first_flight_num = first_seg.get("flightNumber", "")
    flight_number = f"{airline_code}{first_flight_num}" if first_flight_num else ""

    # Build departure/arrival datetime from date + time
    dep_date = itinerary.get("departureDate", "")
    dep_time = itinerary.get("departureTime", "")
    arr_date = itinerary.get("arrivalDate", "")
    arr_time = itinerary.get("arrivalTime", "")
    departure_dt = f"{dep_date}T{dep_time}" if dep_date and dep_time else ""
    arrival_dt = f"{arr_date}T{arr_time}" if arr_date and arr_time else ""

    normalized_segments = []
    for seg in segments_raw:
        seg_dep_date = seg.get("departureDate", "")
        seg_dep_time = seg.get("departureTime", "")
        seg_arr_date = seg.get("arrivalDate", "")
        seg_arr_time = seg.get("arrivalTime", "")
        seg_code = seg.get("airlineCode", "")
        seg_num = seg.get("flightNumber", "")
        normalized_segments.append({
            "airline": seg_code,
            "airline_name": seg.get("airlineName", ""),
            "flight_number": f"{seg_code}{seg_num}" if seg_num else "",
            "origin": seg.get("departureAirportCode", ""),
            "destination": seg.get("arrivalAirportCode", ""),
            "departure_time": f"{seg_dep_date}T{seg_dep_time}"
            if seg_dep_date and seg_dep_time
            else "",
            "arrival_time": f"{seg_arr_date}T{seg_arr_time}"
            if seg_arr_date and seg_arr_time
            else "",
            "duration_minutes": seg.get("duration", 0),
        })

    return {
        "source": "google_flights",
        "price": price,
        "currency": currency,
        "airline": airline_code,
        "airline_name": airline_name,
        "flight_number": flight_number,
        "origin": origin,
        "destination": destination,
        "departure_time": departure_dt,
        "arrival_time": arrival_dt,
        "duration_minutes": total_duration,
        "stops": stops,
        "segments": normalized_segments,
        "return_segments": [],
        "booking_url": "",
        "booking_token": itinerary.get("bookingToken") or "",
    }


def deduplicate_flights(flights: list[dict]) -> list[dict]:
    """Remove duplicate flights keeping the lowest price per flight_number+departure_time."""
    seen: dict[str, dict] = {}
    for flight in flights:
        key = f"{flight['flight_number']}_{flight['departure_time']}"
        if key not in seen or flight["price"] < seen[key]["price"]:
            seen[key] = flight
    return list(seen.values())


# ---------------------------------------------------------------------------
# Hotel normalizers
# ---------------------------------------------------------------------------


def normalize_kiwi_hotel(
    hotel: dict,
    currency: str = "TWD",
    checkin: str = "",
    checkout: str = "",
) -> dict:
    """Normalize a Kiwi ``stays/search/by-coordinates`` result into the common format.

    Each entry of ``data.results`` carries ``basicPropertyData`` (id, name,
    location, starRating, reviews, photos), ``displayName.text`` and
    ``priceDisplayInfo.displayPrice.amountPerStay`` (total for the whole stay,
    in the requested ``currency_code``).
    """
    basic = hotel.get("basicPropertyData") or {}
    name = (hotel.get("displayName") or {}).get("text") or basic.get("name", "")

    stars = (basic.get("starRating") or {}).get("value") or 0

    reviews = basic.get("reviews") or {}
    review_count = reviews.get("reviewsCount")
    review_count = int(review_count) if review_count is not None else None
    score = reviews.get("totalScore")
    # 0.0 with no reviews means "unrated", not a 0/10 score
    user_rating = float(score) if score and review_count else None

    per_stay = (
        (hotel.get("priceDisplayInfo") or {}).get("displayPrice", {}).get("amountPerStay", {})
    )
    total_price = round(float(per_stay.get("amountUnformatted") or 0), 2)
    price_currency = per_stay.get("currency") or currency

    nights = _count_nights(checkin, checkout)
    price_per_night = round(total_price / nights, 2) if nights else total_price

    location = basic.get("location") or {}
    lat = location.get("latitude")
    lng = location.get("longitude")

    photo = (
        ((basic.get("photos") or {}).get("main") or {}).get("lowResJpegUrl") or {}
    ).get("absoluteUrl", "")

    # The response carries no deep link; leave empty rather than guess a URL.
    booking_url = ""

    free_cancel = any(
        b.get("freeCancellationUntil") for b in hotel.get("blocks") or [] if isinstance(b, dict)
    )

    return {
        "source": "kiwi",
        "name": name,
        "address": location.get("address", ""),
        "latitude": float(lat) if lat is not None else None,
        "longitude": float(lng) if lng is not None else None,
        "star_rating": int(stars),
        "user_rating": user_rating,
        "review_count": review_count,
        "price_per_night": price_per_night,
        "total_price": total_price,
        "currency": price_currency,
        "amenities": [],
        "images": [photo] if photo else [],
        "booking_url": booking_url,
        "cancellation_policy": "Free cancellation" if free_cancel else None,
    }


def deduplicate_hotels(hotels: list[dict]) -> list[dict]:
    """Remove duplicate hotels keeping the lowest price per name+city."""
    seen: dict[str, dict] = {}
    for hotel in hotels:
        key = hotel.get("name", "").lower().strip()
        if not key:
            continue
        if key not in seen or hotel.get("price_per_night", 0) < seen[key].get(
            "price_per_night", 0
        ):
            seen[key] = hotel
    return list(seen.values())


def _count_nights(checkin: str, checkout: str) -> int:
    """Count nights between checkin/checkout date strings (YYYY-MM-DD)."""
    if not checkin or not checkout:
        return 1
    try:
        from datetime import date as date_type

        ci = date_type.fromisoformat(checkin)
        co = date_type.fromisoformat(checkout)
        delta = (co - ci).days
        return max(delta, 1)
    except ValueError:
        return 1
