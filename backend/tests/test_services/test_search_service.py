import copy
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.schemas.search import (
    AdventureSearchRequest,
    DirectSearchRequest,
    FlightSearchRequest,
    HotelSearchRequest,
)
from app.services.search_service import SearchService

REAL = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "kiwi_responses.json").read_text()
)

GF_DIRECT = {
    "airlineCode": "CI",
    "airlineName": "China Airlines",
    "departureAirport": "TPE",
    "arrivalAirport": "NRT",
    "departureDate": "2026-04-01",
    "arrivalDate": "2026-04-01",
    "departureTime": "08:30",
    "arrivalTime": "12:45",
    "durationMinutes": 255,
    "stops": 0,
    "price": 6790,
    "segments": [{"flightNumber": "100", "airlineCode": "CI"}],
}
GF_ONE_STOP = {
    **GF_DIRECT,
    "airlineCode": "KE",
    "durationMinutes": 480,
    "stops": 1,
    "price": 5200,
    "segments": [{"flightNumber": "692", "airlineCode": "KE"}],
}


def _patch_sources(service, gf=None, kiwi=None):
    """Patch both flight sources. A value that is an Exception is raised."""

    def _mock(value):
        if isinstance(value, Exception):
            return AsyncMock(side_effect=value)
        return AsyncMock(return_value=value or [])

    return (
        patch.object(service.google_flights, "search_flights", new=_mock(gf)),
        patch.object(service.kiwi, "search_flights", new=_mock(kiwi)),
    )


def test_service_has_no_removed_sources():
    service = SearchService()
    assert not hasattr(service, "amadeus")
    assert not hasattr(service, "skyscanner")


async def test_search_flights_returns_response(test_user):
    service = SearchService()
    p1, p2 = _patch_sources(service)
    with p1, p2:
        request = FlightSearchRequest(origin="TPE", destination="NRT", date_from="2026-04-01")
        result = await service.search_flights(request, test_user)
    assert result.flights == []
    assert result.total_results == 0
    assert result.type == "flight"
    assert result.search_id


async def test_search_flights_applies_max_stops(test_user):
    service = SearchService()
    p1, p2 = _patch_sources(service, gf=[GF_DIRECT, GF_ONE_STOP])
    with p1, p2:
        request = FlightSearchRequest(
            origin="TPE", destination="NRT", date_from="2026-04-01", max_stops=0
        )
        result = await service.search_flights(request, test_user)
    assert [f.stops for f in result.flights] == [0]


async def test_search_flights_survives_one_source_failing(test_user):
    service = SearchService()
    p1, p2 = _patch_sources(service, gf=[GF_DIRECT], kiwi=RuntimeError("kiwi down"))
    with p1, p2:
        request = FlightSearchRequest(origin="TPE", destination="NRT", date_from="2026-04-01")
        result = await service.search_flights(request, test_user)
    assert result.total_results == 1
    assert result.flights[0].provider == "google_flights"


async def test_search_direct_uses_nonstop_flights_from_sources(test_user):
    service = SearchService()
    p1, p2 = _patch_sources(service, gf=[GF_DIRECT, GF_ONE_STOP], kiwi=RuntimeError("down"))
    with p1, p2:
        request = DirectSearchRequest(
            origin="TPE", destination="NRT", date_from="2026-04-01", date_to="2026-04-05"
        )
        result = await service.search_direct(request, test_user)
    assert result.total_direct_flights == 1
    assert result.recommendations[0].flight.stops == 0
    assert result.recommendations[0].rank == 1


async def test_search_adventure_uses_kiwi_deals(test_user):
    service = SearchService()
    deals = REAL["deals"]["data"]["itineraries"]
    with patch.object(
        service.kiwi, "search_deals", new=AsyncMock(return_value=deals)
    ) as mock_deals:
        request = AdventureSearchRequest(
            origin="tpe", date_from="2026-12-01", date_to="2027-01-31"
        )
        result = await service.search_adventure(request, test_user)
    mock_deals.assert_awaited_once()
    assert mock_deals.await_args.kwargs["query"] == "TPE"
    first = result.adventures[0]
    assert first.destination["airport"] == "CJU"
    assert first.destination["city"] == "濟州"
    assert first.destination["country"] == "南韓"
    assert first.price.amount == 4577.0
    assert first.best_flight.provider == "kiwi"


async def test_search_adventure_drops_deals_before_date_from(test_user):
    service = SearchService()
    deals = copy.deepcopy(REAL["deals"]["data"]["itineraries"])
    with patch.object(service.kiwi, "search_deals", new=AsyncMock(return_value=deals)):
        request = AdventureSearchRequest(
            origin="TPE", date_from="2030-01-01", date_to="2030-01-31"
        )
        result = await service.search_adventure(request, test_user)
    assert result.adventures == []


async def test_search_hotels_geocodes_then_searches_by_coordinates(test_user):
    service = SearchService()
    hotels = REAL["hotels"]["data"]["results"]
    with (
        patch.object(service.kiwi, "geocode", new=AsyncMock(return_value=(35.68, 139.69))),
        patch.object(
            service.kiwi, "search_hotels_by_coordinates", new=AsyncMock(return_value=hotels)
        ) as mock_search,
    ):
        request = HotelSearchRequest(
            location="Tokyo", check_in="2027-01-20", check_out="2027-01-23", guests=2
        )
        result = await service.search_hotels(request, test_user)
    assert mock_search.await_args.args[:2] == (35.68, 139.69)
    assert result.total_results == 1
    assert result.hotels[0].provider == "kiwi"
    assert result.hotels[0].total_price == 7259.13
    link = result.hotels[0].booking_url
    assert "dest_id=17797320" in link and "group_adults=2" in link
    assert "checkin=2027-01-20" in link and "checkout=2027-01-23" in link


async def test_search_hotels_unknown_location_returns_empty(test_user):
    service = SearchService()
    with patch.object(service.kiwi, "geocode", new=AsyncMock(return_value=None)):
        request = HotelSearchRequest(
            location="xyznowhere", check_in="2027-01-20", check_out="2027-01-23"
        )
        result = await service.search_hotels(request, test_user)
    assert result.type == "hotel"
    assert result.hotels == []
    assert result.total_results == 0


async def test_search_flights_passes_user_currency_to_every_source(test_user):
    service = SearchService()
    p1, p2 = _patch_sources(service)
    with p1 as gf_mock, p2 as kiwi_mock:
        request = FlightSearchRequest(
            origin="TPE", destination="NRT", date_from="2026-04-01", currency="USD"
        )
        await service.search_flights(request, test_user)
    assert gf_mock.await_args.kwargs["currency"] == "USD"
    assert kiwi_mock.await_args.kwargs["currency"] == "USD"


async def test_search_direct_asks_kiwi_for_direct_flights_only(test_user):
    service = SearchService()
    p1, p2 = _patch_sources(service)
    with p1, p2 as kiwi_mock:
        request = DirectSearchRequest(
            origin="TPE", destination="NRT", date_from="2026-04-01", date_to="2026-04-05"
        )
        await service.search_direct(request, test_user)
    assert kiwi_mock.await_args.kwargs["stops"] == 0


async def test_search_flights_without_max_stops_allows_connections_on_kiwi(test_user):
    service = SearchService()
    p1, p2 = _patch_sources(service)
    with p1, p2 as kiwi_mock:
        request = FlightSearchRequest(origin="TPE", destination="NRT", date_from="2026-04-01")
        await service.search_flights(request, test_user)
    assert kiwi_mock.await_args.kwargs["stops"] == 2


# --- RapidAPI quota used up (429 backoff) -> QuotaExceededError, not "no results" ---


@pytest.fixture
def quota_exhausted():
    import time

    from app.clients.rapidapi_base import RapidAPIBaseClient
    from app.config import settings

    hosts = [settings.RAPIDAPI_KIWI_HOST, settings.RAPIDAPI_GOOGLE_FLIGHTS_HOST]
    for host in hosts:
        RapidAPIBaseClient._blocked_until[host] = time.monotonic() + 600
    yield
    for host in hosts:
        RapidAPIBaseClient._blocked_until.pop(host, None)


async def test_search_flights_raises_when_quota_exhausted(test_user, quota_exhausted):
    from app.clients.rapidapi_base import QuotaExceededError

    service = SearchService()
    with pytest.raises(QuotaExceededError):
        await service.search_flights(
            FlightSearchRequest(origin="TPE", destination="NRT", date_from="2026-04-01"),
            test_user,
        )


async def test_search_hotels_raises_when_quota_exhausted(test_user, quota_exhausted):
    from app.clients.rapidapi_base import QuotaExceededError

    service = SearchService()
    with pytest.raises(QuotaExceededError):
        await service.search_hotels(
            HotelSearchRequest(location="Tokyo", check_in="2027-01-20", check_out="2027-01-23"),
            test_user,
        )


async def test_search_adventure_raises_when_quota_exhausted(test_user, quota_exhausted):
    from app.clients.rapidapi_base import QuotaExceededError
    from app.schemas.search import AdventureSearchRequest

    service = SearchService()
    with pytest.raises(QuotaExceededError):
        await service.search_adventure(
            AdventureSearchRequest(origin="TPE", date_from="2027-01-20", date_to="2027-01-27"),
            test_user,
        )
