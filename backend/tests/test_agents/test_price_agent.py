import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.agents.price_agent import PriceAgent

REAL = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "kiwi_responses.json").read_text()
)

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


def test_price_agent_has_no_removed_sources():
    agent = PriceAgent()
    assert not hasattr(agent, "amadeus")
    assert not hasattr(agent, "skyscanner")
    assert not hasattr(agent, "_extract_cheapest_amadeus")


async def test_compare_flight_prices_two_sources():
    agent = PriceAgent()
    with (
        patch.object(
            agent.google_flights, "search_flights", new=AsyncMock(return_value=[GF_FLIGHT])
        ),
        patch.object(agent.kiwi, "search_flights", new=AsyncMock(side_effect=RuntimeError("x"))),
    ):
        result = await agent.execute_tool(
            "compare_prices",
            {
                "item_type": "flight",
                "search_params": {"origin": "TPE", "destination": "NRT", "date": "2026-04-01"},
            },
        )
    assert result["sources_checked"] == ["google_flights"]
    assert result["best_source"] == "google_flights"
    assert result["comparisons"][0]["price"] == 6790


async def test_compare_hotel_prices_uses_kiwi_coordinates():
    agent = PriceAgent()
    with (
        patch.object(agent.kiwi, "geocode", new=AsyncMock(return_value=(35.68, 139.69))),
        patch.object(
            agent.kiwi, "search_hotels_by_coordinates",
            new=AsyncMock(return_value=REAL["hotels"]["data"]["results"]),
        ),
    ):
        result = await agent.execute_tool(
            "compare_prices",
            {
                "item_type": "hotel",
                "search_params": {
                    "location": "Tokyo", "check_in": "2027-01-20", "check_out": "2027-01-23",
                },
            },
        )
    assert result["sources_checked"] == ["kiwi"]
    assert result["total"] == 1


@pytest.mark.parametrize(
    "params",
    [
        {
            "item_type": "flight",
            "search_params": {"origin": "TPE", "destination": "NRT", "date": "2026-04-01"},
        },
        {
            "item_type": "hotel",
            "search_params": {
                "location": "Tokyo", "check_in": "2027-01-20", "check_out": "2027-01-23",
            },
        },
    ],
)
async def test_compare_prices_reports_quota_exhausted(quota_exhausted, params):
    result = await PriceAgent(locale="en").run_tool("compare_prices", params)
    assert result["code"] == "quota_exceeded"
