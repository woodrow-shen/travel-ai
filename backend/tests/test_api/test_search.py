from unittest.mock import AsyncMock, patch

from httpx import AsyncClient

# Every external client call is mocked: the RapidAPI free plans allow only
# ~110-120 requests/month, so tests must never hit the real APIs.


@patch(
    "app.services.search_service.KiwiClient.search_flights",
    new_callable=AsyncMock,
    return_value=[],
)
@patch(
    "app.services.search_service.GoogleFlightsClient.search_flights",
    new_callable=AsyncMock,
    return_value=[],
)
async def test_search_flights(mock_gf, mock_kiwi, client: AsyncClient, auth_headers):
    resp = await client.post(
        "/api/v1/search/flights",
        json={
            "origin": "TPE",
            "destination": "NRT",
            "date_from": "2026-04-01",
            "passengers": 1,
        },
        headers=auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "flights" in data
    assert "total_results" in data
    assert "search_id" in data
    assert data["type"] == "flight"


@patch(
    "app.services.search_service.KiwiClient.geocode",
    new_callable=AsyncMock,
    return_value=None,
)
async def test_search_hotels(mock_geocode, client: AsyncClient, auth_headers):
    resp = await client.post(
        "/api/v1/search/hotels",
        json={
            "location": "Tokyo",
            "check_in": "2026-04-01",
            "check_out": "2026-04-05",
        },
        headers=auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["type"] == "hotel"
    assert "hotels" in data


async def test_search_direct_requires_premium(client: AsyncClient, auth_headers):
    resp = await client.post(
        "/api/v1/search/direct",
        json={
            "origin": "TPE",
            "destination": "NRT",
            "date_from": "2026-04-01",
            "date_to": "2026-04-10",
        },
        headers=auth_headers,
    )
    assert resp.status_code == 403


MOCK_GF_DIRECT = [
    {
        "airlineCode": "BR",
        "airlineName": "EVA Air",
        "departureAirport": "TPE",
        "arrivalAirport": "NRT",
        "departureDate": "2026-04-01",
        "arrivalDate": "2026-04-01",
        "departureTime": "08:00",
        "arrivalTime": "12:25",
        "durationMinutes": 205,
        "stops": 0,
        "price": 9800,
        "segments": [{"flightNumber": "198", "airlineCode": "BR"}],
    }
]


@patch(
    "app.services.search_service.KiwiClient.search_flights",
    new_callable=AsyncMock,
    return_value=[],
)
@patch(
    "app.services.search_service.GoogleFlightsClient.search_flights",
    new_callable=AsyncMock,
    return_value=MOCK_GF_DIRECT,
)
async def test_search_direct_premium_ok(
    mock_gf, mock_kiwi, client: AsyncClient, premium_auth_headers
):
    resp = await client.post(
        "/api/v1/search/direct",
        json={
            "origin": "TPE",
            "destination": "NRT",
            "date_from": "2026-04-01",
            "date_to": "2026-04-10",
        },
        headers=premium_auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_direct_flights"] == 1
    assert data["recommendations"][0]["flight"]["provider"] == "google_flights"


@patch(
    "app.services.search_service.KiwiClient.search_deals",
    new_callable=AsyncMock,
    return_value=[],
)
async def test_search_adventure(mock_deals, client: AsyncClient, auth_headers):
    resp = await client.post(
        "/api/v1/search/adventure",
        json={
            "origin": "TPE",
            "date_from": "2026-04-01",
            "date_to": "2026-04-10",
        },
        headers=auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "adventures" in data
    assert data["origin"] == "TPE"
    mock_deals.assert_awaited_once()


async def test_search_unauthenticated(client: AsyncClient):
    resp = await client.post(
        "/api/v1/search/flights",
        json={
            "origin": "TPE",
            "destination": "NRT",
            "date_from": "2026-04-01",
        },
    )
    assert resp.status_code == 401
