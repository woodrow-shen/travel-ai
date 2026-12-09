import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.agents.search_agent import SearchAgent

REAL = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "kiwi_responses.json").read_text()
)

GF_DIRECT = {
    "airlineCode": "JL",
    "airlineName": "Japan Airlines",
    "departureAirport": "HND",
    "arrivalAirport": "FUK",
    "departureDate": "2026-04-01",
    "arrivalDate": "2026-04-01",
    "departureTime": "08:00",
    "arrivalTime": "10:00",
    "durationMinutes": 120,
    "stops": 0,
    "price": 3200,
    "segments": [{"flightNumber": "305", "airlineCode": "JL"}],
}
GF_ONE_STOP = {**GF_DIRECT, "airlineCode": "MM", "stops": 1, "price": 2100,
               "segments": [{"flightNumber": "501", "airlineCode": "MM"}]}


async def test_search_agent_properties():
    agent = SearchAgent()
    assert agent.name == "search"
    assert "search" in agent.system_prompt.lower()
    assert len(agent.tools) > 0


def test_search_agent_has_no_removed_sources():
    agent = SearchAgent()
    assert not hasattr(agent, "amadeus")
    assert not hasattr(agent, "skyscanner")


async def test_resolve_gateway_hubs_japan():
    agent = SearchAgent()
    result = await agent.execute_tool("resolve_gateway_hubs", {"destination": "FKS"})
    assert result["needs_multi_segment"] is True
    assert result["country"] == "JP"
    assert "NRT" in result["gateway_hubs"]
    assert "HND" in result["gateway_hubs"]


async def test_resolve_gateway_hubs_no_hub():
    agent = SearchAgent()
    result = await agent.execute_tool("resolve_gateway_hubs", {"destination": "NRT"})
    assert result["needs_multi_segment"] is False


async def test_search_flights_two_sources_and_max_stops():
    agent = SearchAgent()
    with (
        patch.object(
            agent.google_flights, "search_flights",
            new=AsyncMock(return_value=[GF_DIRECT, GF_ONE_STOP]),
        ),
        patch.object(agent.kiwi, "search_flights", new=AsyncMock(side_effect=RuntimeError("x"))),
    ):
        result = await agent.execute_tool(
            "search_flights",
            {"origin": "HND", "destination": "FUK", "date_from": "2026-04-01", "max_stops": 0},
        )
    assert result["sources"] == ["google_flights"]
    assert result["total"] == 1
    assert result["flights"][0]["stops"] == 0


async def test_search_domestic_flights_uses_google_flights_with_discount():
    agent = SearchAgent()
    with patch.object(
        agent.google_flights, "search_flights", new=AsyncMock(return_value=[GF_DIRECT])
    ):
        result = await agent.execute_tool(
            "search_domestic_flights",
            {"country": "JP", "origin": "HND", "destination": "FUK", "date": "2026-04-01"},
        )
    assert result["total"] == 1
    flight = result["flights"][0]
    assert flight["source"] == "google_flights"
    assert flight["airline"] == "JL"
    assert flight["foreigner_discount"]["name"] == "Japan Explorer Pass"


async def test_search_hotels_uses_kiwi_coordinates():
    agent = SearchAgent()
    with (
        patch.object(agent.kiwi, "geocode", new=AsyncMock(return_value=(35.68, 139.69))),
        patch.object(
            agent.kiwi, "search_hotels_by_coordinates",
            new=AsyncMock(return_value=REAL["hotels"]["data"]["results"]),
        ),
    ):
        result = await agent.execute_tool(
            "search_hotels",
            {
                "location": "Tokyo", "check_in": "2027-01-20", "check_out": "2027-01-23",
                "guests": 2,
            },
        )
    assert result["sources"] == ["kiwi"]
    assert result["total"] == 1
    assert result["hotels"][0]["total_price"] == 7259.13
    assert "group_adults=2" in result["hotels"][0]["booking_url"]


async def test_unknown_tool():
    agent = SearchAgent()
    result = await agent.execute_tool("nonexistent", {})
    assert "error" in result


# --- RapidAPI quota used up: tools report it instead of "no results" ---


@pytest.mark.parametrize(
    ("tool", "params"),
    [
        ("search_flights", {"origin": "TPE", "destination": "NRT", "date_from": "2026-04-01"}),
        (
            "search_hotels",
            {"location": "Tokyo", "check_in": "2027-01-20", "check_out": "2027-01-23"},
        ),
        (
            "search_domestic_flights",
            {"country": "JP", "origin": "HND", "destination": "FUK", "date": "2026-04-01"},
        ),
    ],
)
async def test_search_tools_report_quota_exhausted(quota_exhausted, tool, params):
    result = await SearchAgent(locale="en").run_tool(tool, params)
    assert result["code"] == "quota_exceeded"
    assert "request limit" in result["error"]
