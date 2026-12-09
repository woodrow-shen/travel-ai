import json
from pathlib import Path

from app.clients.normalizer import (
    deduplicate_flights,
    deduplicate_hotels,
    normalize_google_flights_flight,
    normalize_kiwi_flight,
    normalize_kiwi_hotel,
)
from app.schemas.search import (
    normalized_dict_to_flight_result,
    normalized_dict_to_hotel_result,
)

# Real /stays/search/by-coordinates response captured 2026-12-09 (trimmed to 1 result)
REAL = json.loads((Path(__file__).parent.parent / "fixtures" / "kiwi_responses.json").read_text())
REAL_HOTEL = REAL["hotels"]["data"]["results"][0]

# --- Kiwi Normalization ---


KIWI_ITINERARY = {
    "id": "kiwi-itin-001",
    "price": {"amount": "6790", "priceBeforeDiscount": "6790"},
    "duration": 21000,
    "sector": {
        "id": "sector-001",
        "duration": 21000,
        "sectorSegments": [
            {
                "segment": {
                    "source": {
                        "station": {
                            "code": "TPE", "name": "桃園機場",
                            "type": "AIRPORT",
                            "city": {"name": "台北"},
                            "country": {"code": "TW"},
                        },
                        "localTime": "2026-04-01T02:50:00",
                    },
                    "destination": {
                        "station": {
                            "code": "ICN", "name": "仁川機場",
                            "type": "AIRPORT",
                            "city": {"name": "首爾"},
                            "country": {"code": "KR"},
                        },
                        "localTime": "2026-04-01T06:15:00",
                    },
                    "duration": 8400,
                    "type": "FLIGHT",
                    "code": "6154",
                    "carrier": {"name": "Jeju Air", "code": "7C"},
                    "operatingCarrier": {"name": "Jeju Air", "code": "7C"},
                },
                "layover": {"duration": 4200},
            },
            {
                "segment": {
                    "source": {
                        "station": {"code": "ICN", "name": "仁川機場", "type": "AIRPORT"},
                        "localTime": "2026-04-01T07:25:00",
                    },
                    "destination": {
                        "station": {"code": "NRT", "name": "成田機場", "type": "AIRPORT"},
                        "localTime": "2026-04-01T10:15:00",
                    },
                    "duration": 6600,
                    "type": "FLIGHT",
                    "code": "901",
                    "carrier": {"name": "Korean Air", "code": "KE"},
                    "operatingCarrier": {"name": "Korean Air", "code": "KE"},
                },
                "layover": None,
            },
        ],
    },
    "pnrCount": 2,
    "bagsInfo": {"includedHandBag": True, "includedCheckedBag": False},
    "bookingOptions": [
        {
            "edges": [
                {
                    "node": {
                        "bookingUrl": "https://booking.kiwi.com/flight1",
                        "price": {"amount": "6790"},
                    }
                }
            ]
        }
    ],
}


def test_normalize_kiwi_flight():
    result = normalize_kiwi_flight(KIWI_ITINERARY)

    assert result["source"] == "kiwi"
    assert result["price"] == 6790
    assert result["currency"] == "TWD"
    assert result["airline"] == "7C"
    assert result["airline_name"] == "Jeju Air"
    assert result["flight_number"] == "7C6154"
    assert result["origin"] == "TPE"
    assert result["destination"] == "NRT"  # Final destination, not the ICN connection
    assert result["departure_time"] == "2026-04-01T02:50:00"
    assert result["arrival_time"] == "2026-04-01T10:15:00"  # Last segment arrival
    assert result["duration_minutes"] == 350  # 21000 / 60
    assert result["stops"] == 1  # 2 segments - 1
    assert result["booking_url"] == "https://booking.kiwi.com/flight1"
    assert result["bags_info"] == {"includedHandBag": True, "includedCheckedBag": False}
    assert result["is_virtual_interlining"] is True  # pnrCount=2
    assert len(result["segments"]) == 2
    assert result["segments"][0]["flight_number"] == "7C6154"
    assert result["segments"][0]["duration_minutes"] == 140  # 8400 / 60
    assert result["segments"][1]["flight_number"] == "KE901"
    assert result["segments"][1]["duration_minutes"] == 110  # 6600 / 60


def test_normalize_kiwi_flight_single_segment():
    """Single-segment flight should have 0 stops."""
    itin = {
        **KIWI_ITINERARY,
        "sector": {
            "duration": 8400,
            "sectorSegments": [KIWI_ITINERARY["sector"]["sectorSegments"][0]],
        },
        "pnrCount": 1,
    }
    result = normalize_kiwi_flight(itin)
    assert result["stops"] == 0
    assert result["is_virtual_interlining"] is False


def test_normalize_kiwi_flight_no_booking_options():
    itin = {**KIWI_ITINERARY, "bookingOptions": []}
    result = normalize_kiwi_flight(itin)
    assert result["booking_url"] == ""


# --- Google Flights Normalization ---


GOOGLE_FLIGHTS_ITINERARY = {
    "airlineCode": "CI",
    "airlineName": "China Airlines",
    "departureAirport": "TPE",
    "arrivalAirport": "NRT",
    "departureDate": "2026-04-01",
    "arrivalDate": "2026-04-01",
    "durationMinutes": 255,
    "hasStop": False,
    "stops": 0,
    "price": 6790,
    "segments": [
        {
            "departureAirportCode": "TPE",
            "departureAirportName": "Taiwan Taoyuan International Airport",
            "arrivalAirportCode": "NRT",
            "arrivalAirportName": "Narita International Airport",
            "departureTime": "08:30",
            "arrivalTime": "12:45",
            "departureDate": "2026-04-01",
            "arrivalDate": "2026-04-01",
            "airlineCode": "CI",
            "flightNumber": "100",
            "airlineName": "China Airlines",
            "duration": 255,
        }
    ],
    "departureTime": "08:30",
    "arrivalTime": "12:45",
}

GOOGLE_FLIGHTS_MULTISEG_ITINERARY = {
    "airlineCode": "KE",
    "airlineName": "Korean Air",
    "departureAirport": "TPE",
    "arrivalAirport": "NRT",
    "departureDate": "2026-04-01",
    "arrivalDate": "2026-04-01",
    "durationMinutes": 435,
    "hasStop": True,
    "stops": 1,
    "price": 5200,
    "segments": [
        {
            "departureAirportCode": "TPE",
            "arrivalAirportCode": "ICN",
            "departureTime": "14:00",
            "arrivalTime": "17:30",
            "departureDate": "2026-04-01",
            "arrivalDate": "2026-04-01",
            "airlineCode": "KE",
            "flightNumber": "186",
            "airlineName": "Korean Air",
            "duration": 150,
        },
        {
            "departureAirportCode": "ICN",
            "arrivalAirportCode": "NRT",
            "departureTime": "19:00",
            "arrivalTime": "21:15",
            "departureDate": "2026-04-01",
            "arrivalDate": "2026-04-01",
            "airlineCode": "KE",
            "flightNumber": "703",
            "airlineName": "Korean Air",
            "duration": 135,
        },
    ],
    "departureTime": "14:00",
    "arrivalTime": "21:15",
}


def test_normalize_google_flights_flight():
    result = normalize_google_flights_flight(GOOGLE_FLIGHTS_ITINERARY)

    assert result["source"] == "google_flights"
    assert result["price"] == 6790
    assert result["currency"] == "TWD"
    assert result["airline"] == "CI"
    assert result["airline_name"] == "China Airlines"
    assert result["flight_number"] == "CI100"
    assert result["origin"] == "TPE"
    assert result["destination"] == "NRT"
    assert result["departure_time"] == "2026-04-01T08:30"
    assert result["arrival_time"] == "2026-04-01T12:45"
    assert result["duration_minutes"] == 255
    assert result["stops"] == 0
    assert len(result["segments"]) == 1
    assert result["segments"][0]["airline"] == "CI"
    assert result["segments"][0]["flight_number"] == "CI100"
    assert result["return_segments"] == []
    assert result["booking_url"] == ""


def test_normalize_google_flights_flight_multi_segment():
    result = normalize_google_flights_flight(GOOGLE_FLIGHTS_MULTISEG_ITINERARY)

    assert result["stops"] == 1
    assert result["duration_minutes"] == 435
    assert result["origin"] == "TPE"
    assert result["destination"] == "NRT"
    assert len(result["segments"]) == 2
    assert result["segments"][0]["flight_number"] == "KE186"
    assert result["segments"][0]["origin"] == "TPE"
    assert result["segments"][0]["destination"] == "ICN"
    assert result["segments"][1]["flight_number"] == "KE703"
    assert result["segments"][1]["origin"] == "ICN"
    assert result["segments"][1]["destination"] == "NRT"


def test_normalize_google_flights_flight_empty():
    result = normalize_google_flights_flight({"segments": [], "price": 0})

    assert result["source"] == "google_flights"
    assert result["price"] == 0
    assert result["origin"] == ""
    assert result["destination"] == ""
    assert result["segments"] == []


def test_normalize_google_flights_flight_currency():
    result = normalize_google_flights_flight(GOOGLE_FLIGHTS_ITINERARY, currency="USD")
    assert result["currency"] == "USD"


# --- Deduplication ---


def test_deduplication():
    flights = [
        {
            "source": "google_flights",
            "flight_number": "CI100",
            "departure_time": "2026-04-01T08:00:00",
            "price": 7500,
        },
        {
            "source": "kiwi",
            "flight_number": "CI100",
            "departure_time": "2026-04-01T08:00:00",
            "price": 7200,
        },
        {
            "source": "google_flights",
            "flight_number": "CI100",
            "departure_time": "2026-04-01T08:00:00",
            "price": 7800,
        },
        {
            "source": "google_flights",
            "flight_number": "LJ752",
            "departure_time": "2026-04-01T02:40:00",
            "price": 7121,
        },
    ]

    result = deduplicate_flights(flights)

    assert len(result) == 2
    # CI100: lowest price should be from kiwi (7200)
    ci100 = [f for f in result if f["flight_number"] == "CI100"][0]
    assert ci100["price"] == 7200
    assert ci100["source"] == "kiwi"
    # LJ752: only one entry
    lj752 = [f for f in result if f["flight_number"] == "LJ752"][0]
    assert lj752["price"] == 7121


def test_deduplication_empty():
    assert deduplicate_flights([]) == []


def test_deduplication_no_duplicates():
    flights = [
        {"flight_number": "CI100", "departure_time": "2026-04-01T08:00:00", "price": 7500},
        {"flight_number": "CI101", "departure_time": "2026-04-01T10:00:00", "price": 8000},
    ]
    result = deduplicate_flights(flights)
    assert len(result) == 2



def test_normalize_kiwi_flight_return_segments_empty():
    """Kiwi normalizer always returns empty return_segments (TODO)."""
    result = normalize_kiwi_flight(KIWI_ITINERARY)
    assert result["return_segments"] == []


# --- Schema converter: return segments ---


_ROUNDTRIP_DICT = {
    "source": "google_flights",
    "airline": "CI",
    "flight_number": "CI100",
    "origin": "TPE",
    "destination": "NRT",
    "departure_time": "2026-04-01T08:00:00",
    "arrival_time": "2026-04-01T12:00:00",
    "duration_minutes": 180,
    "stops": 0,
    "price": 9000.0,
    "currency": "TWD",
    "segments": [],
    "return_segments": [
        {
            "airline": "CI",
            "flight_number": "CI101",
            "origin": "NRT",
            "destination": "TPE",
            "departure_time": "2026-04-05T13:00:00",
            "arrival_time": "2026-04-05T16:00:00",
            "duration_minutes": 240,
        }
    ],
}


def test_normalized_dict_to_flight_result_with_return_segments():
    flight = normalized_dict_to_flight_result(_ROUNDTRIP_DICT)

    assert flight.return_segments is not None
    assert len(flight.return_segments) == 1
    assert flight.return_segments[0].departure_airport == "NRT"
    assert flight.return_segments[0].arrival_airport == "TPE"
    assert flight.return_segments[0].flight_number == "CI101"


def test_normalized_dict_to_flight_result_oneway_no_return():
    flight = normalized_dict_to_flight_result({**_ROUNDTRIP_DICT, "return_segments": []})

    assert flight.return_segments is None


# --- Hotel Normalizer (Kiwi /stays/search/by-coordinates) ---


def test_normalize_kiwi_hotel_real_response():
    result = normalize_kiwi_hotel(
        REAL_HOTEL, currency="TWD", checkin="2027-01-20", checkout="2027-01-23"
    )

    assert result["source"] == "kiwi"
    assert result["name"].startswith("Le Tour House Shinjuku")
    assert result["currency"] == "TWD"
    assert result["total_price"] == 7259.13
    assert result["price_per_night"] == 2419.71  # 7259.13 / 3 nights
    assert result["latitude"] == REAL_HOTEL["basicPropertyData"]["location"]["latitude"]
    assert result["longitude"] == REAL_HOTEL["basicPropertyData"]["location"]["longitude"]
    assert result["star_rating"] == 3
    assert result["images"] and result["images"][0].startswith("https://")


def test_normalize_kiwi_hotel_booking_url_links_booking_com_hotel():
    """Kiwi stays data is Booking.com's: basicPropertyData.id is the Booking.com hotel id
    (verified 2026-12-10 via /stays/get-detail, which returned the booking.com/hotel/jp/ page).
    """
    from urllib.parse import parse_qs, urlparse

    result = normalize_kiwi_hotel(
        REAL_HOTEL, currency="TWD", checkin="2027-01-20", checkout="2027-01-23", adults=2
    )
    url = urlparse(result["booking_url"])
    query = parse_qs(url.query)

    assert (url.scheme, url.netloc, url.path) == ("https", "www.booking.com", "/searchresults.html")
    assert query["dest_id"] == ["17797320"]
    assert query["dest_type"] == ["hotel"]
    assert query["checkin"] == ["2027-01-20"]
    assert query["checkout"] == ["2027-01-23"]
    assert query["group_adults"] == ["2"]
    assert query["no_rooms"] == ["1"]
    assert query["selected_currency"] == ["TWD"]


def test_normalize_kiwi_hotel_booking_url_omits_missing_dates():
    from urllib.parse import parse_qs, urlparse

    query = parse_qs(urlparse(normalize_kiwi_hotel(REAL_HOTEL)["booking_url"]).query)
    assert query["dest_id"] == ["17797320"]
    assert "checkin" not in query and "checkout" not in query


def test_normalize_kiwi_hotel_without_id_has_no_booking_url():
    assert normalize_kiwi_hotel({"basicPropertyData": {"name": "X"}})["booking_url"] == ""


def test_normalize_kiwi_hotel_review_score_zero_is_none():
    """totalScore 0.0 with 0 reviews means unrated, not a 0/10 rating."""
    result = normalize_kiwi_hotel(REAL_HOTEL)
    assert result["user_rating"] is None
    assert result["review_count"] == 0


def test_normalize_kiwi_hotel_empty():
    result = normalize_kiwi_hotel({})
    assert result["source"] == "kiwi"
    assert result["name"] == ""
    assert result["price_per_night"] == 0.0


def test_deduplicate_hotels():
    hotels = [
        {"name": "Hotel Gracery Shinjuku", "price_per_night": 4500, "source": "kiwi"},
        {"name": "Hotel Gracery Shinjuku", "price_per_night": 4200, "source": "kiwi"},
        {"name": "Shinjuku Granbell Hotel", "price_per_night": 4000, "source": "kiwi"},
    ]
    result = deduplicate_hotels(hotels)
    assert len(result) == 2
    gracery = [h for h in result if "gracery" in h["name"].lower()][0]
    assert gracery["price_per_night"] == 4200


def test_deduplicate_hotels_empty():
    assert deduplicate_hotels([]) == []


def test_normalized_dict_to_hotel_result():
    d = normalize_kiwi_hotel(
        REAL_HOTEL, currency="TWD", checkin="2027-01-20", checkout="2027-01-23"
    )
    hotel = normalized_dict_to_hotel_result(d)

    assert hotel.provider == "kiwi"
    assert hotel.name.startswith("Le Tour House Shinjuku")
    assert hotel.star_rating == 3
    assert hotel.total_price == 7259.13
    assert hotel.id  # non-empty hash


def test_normalized_dict_to_flight_result_null_booking_token():
    """Google Flights roundtrip results carry booking_token: null (seen live 2026-12-09)."""
    flight = normalized_dict_to_flight_result({**_ROUNDTRIP_DICT, "booking_token": None})
    assert flight.booking_token == ""


# --- Kiwi flights: real responses captured 2026-12-10 (TPE->NRT) ---

KIWI_REAL = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "kiwi_flights.json").read_text()
)
KIWI_OW_DIRECT, KIWI_OW_ONE_STOP = KIWI_REAL["oneway"]["data"]["itineraries"]
KIWI_RT = KIWI_REAL["roundtrip"]["data"]["itineraries"][0]


def test_normalize_kiwi_flight_real_oneway_direct():
    """bookingOptions is a dict ({"edges": [...]}) in real responses, not a list."""
    result = normalize_kiwi_flight(KIWI_OW_DIRECT)

    assert result["price"] == 9004
    assert result["stops"] == 0
    assert result["origin"] == "TPE"
    assert result["destination"] == "NRT"
    assert result["booking_url"].startswith("https://www.kiwi.com/zh-tw/booking/")
    assert result["return_segments"] == []


def test_normalize_kiwi_flight_real_oneway_with_stop_uses_final_destination():
    result = normalize_kiwi_flight(KIWI_OW_ONE_STOP)
    segments = KIWI_OW_ONE_STOP["sector"]["sectorSegments"]

    assert result["stops"] == len(segments) - 1 >= 1
    assert result["origin"] == "TPE"
    assert result["destination"] == "NRT"
    last_arrival = segments[-1]["segment"]["destination"]["localTime"]
    assert result["arrival_time"] == last_arrival


def test_normalize_kiwi_flight_real_roundtrip_has_both_legs():
    result = normalize_kiwi_flight(KIWI_RT)

    assert result["price"] == 12017
    assert result["origin"] == "TPE"
    assert result["destination"] == "NRT"
    assert result["stops"] == 1  # outbound has 2 segments
    assert result["duration_minutes"] == 500  # outbound 30000 s
    assert len(result["segments"]) == 2
    assert len(result["return_segments"]) == 1
    back = result["return_segments"][0]
    assert (back["origin"], back["destination"]) == ("NRT", "TPE")
    assert back["flight_number"] == "GK11"
    assert back["departure_time"] == "2027-01-25T22:25:00"


def test_normalize_kiwi_roundtrip_converts_to_flight_result_with_return():
    flight = normalized_dict_to_flight_result(normalize_kiwi_flight(KIWI_RT))
    assert flight.return_segments is not None
    assert flight.return_segments[0].arrival_airport == "TPE"
