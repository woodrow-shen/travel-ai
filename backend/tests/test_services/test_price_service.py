from unittest.mock import AsyncMock, patch

from app.schemas.compare import FlightCompareRequest
from app.services.price_service import PriceService

GF_FLIGHT = {
    "airlineCode": "CI",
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


def test_price_service_has_no_removed_sources():
    service = PriceService()
    assert not hasattr(service, "amadeus")
    assert not hasattr(service, "skyscanner")


async def test_compare_flights_reports_sources_with_results(test_user):
    service = PriceService()
    with (
        patch.object(
            service.google_flights, "search_flights", new=AsyncMock(return_value=[GF_FLIGHT])
        ),
        patch.object(
            service.kiwi, "search_flights", new=AsyncMock(side_effect=RuntimeError("down"))
        ),
    ):
        request = FlightCompareRequest(origin="TPE", destination="NRT", date_from="2026-04-01")
        result = await service.compare_flights(request, test_user)
    assert result.sources == ["google_flights"]
    assert len(result.results) == 1
    assert result.cheapest is not None and result.cheapest.price == 6790
