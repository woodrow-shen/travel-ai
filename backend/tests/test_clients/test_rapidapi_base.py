import time
from unittest.mock import patch

import httpx
import pytest
import respx

from app.clients.rapidapi_base import RapidAPIBaseClient

BASE_URL = "https://test-api.p.rapidapi.com"
HOST = "test-api.p.rapidapi.com"


@pytest.fixture
def base_client():
    with patch("app.clients.rapidapi_base.settings") as mock_settings:
        mock_settings.RAPIDAPI_KEY = "test-api-key"
        client = RapidAPIBaseClient(BASE_URL, HOST)
    yield client


@respx.mock
async def test_get_success(base_client):
    route = respx.get(f"{BASE_URL}/test/path").mock(
        return_value=httpx.Response(200, json={"status": True, "data": [1, 2, 3]})
    )

    result = await base_client._get("/test/path", {"q": "hello"})

    assert result == {"status": True, "data": [1, 2, 3]}
    assert route.called
    request = route.calls[0].request
    assert request.headers["x-rapidapi-key"] == "test-api-key"
    assert request.headers["x-rapidapi-host"] == HOST


@respx.mock
async def test_get_error_returns_empty_dict(base_client):
    respx.get(f"{BASE_URL}/test/fail").mock(
        return_value=httpx.Response(500, json={"error": "server error"})
    )

    result = await base_client._get("/test/fail")

    assert result == {}


@respx.mock
async def test_post_success(base_client):
    route = respx.post(f"{BASE_URL}/test/post").mock(
        return_value=httpx.Response(200, json={"status": True, "result": "ok"})
    )

    result = await base_client._post("/test/post", {"key": "value"})

    assert result == {"status": True, "result": "ok"}
    assert route.called


@respx.mock
async def test_post_error_returns_empty_dict(base_client):
    respx.post(f"{BASE_URL}/test/post-fail").mock(
        return_value=httpx.Response(422, json={"error": "bad request"})
    )

    result = await base_client._post("/test/post-fail", {"bad": "data"})

    assert result == {}


@respx.mock
async def test_get_network_error_returns_empty_dict(base_client):
    respx.get(f"{BASE_URL}/test/timeout").mock(side_effect=httpx.ConnectTimeout("timeout"))

    result = await base_client._get("/test/timeout")

    assert result == {}


async def test_close(base_client):
    await base_client.close()
    # After close, _get returns {} due to internal error handling (client is closed)
    result = await base_client._get("/anything")
    assert result == {}


def test_missing_api_key():
    """When RAPIDAPI_KEY is empty, client still initializes but requests will fail."""
    with patch("app.clients.rapidapi_base.settings") as mock_settings:
        mock_settings.RAPIDAPI_KEY = ""
        client = RapidAPIBaseClient(BASE_URL, HOST)
        assert client._headers["x-rapidapi-key"] == ""


# --- Response cache (saves the small RapidAPI monthly quota) ---


class FakeRedis:
    def __init__(self):
        self.store: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key):
        return self.store.get(key)

    async def setex(self, key, ttl, value):
        self.store[key] = value
        self.ttls[key] = ttl


@pytest.fixture
def fake_redis():
    fake = FakeRedis()
    with (
        patch("app.clients.rapidapi_base.redis_client", fake),
        patch("app.clients.rapidapi_base.settings") as mock_settings,
    ):
        mock_settings.RAPIDAPI_CACHE_TTL = 1800
        yield fake


@respx.mock
async def test_get_serves_repeat_request_from_cache(base_client, fake_redis):
    route = respx.get(f"{BASE_URL}/flights").mock(
        return_value=httpx.Response(200, json={"status": True, "data": [1, 2]})
    )

    first = await base_client._get("/flights", {"from": "TPE", "to": "NRT"})
    second = await base_client._get("/flights", {"to": "NRT", "from": "TPE"})

    assert first == second == {"status": True, "data": [1, 2]}
    assert route.call_count == 1
    assert list(fake_redis.ttls.values()) == [1800]


@respx.mock
async def test_get_cache_key_differs_by_params(base_client, fake_redis):
    route = respx.get(f"{BASE_URL}/flights").mock(
        return_value=httpx.Response(200, json={"status": True, "data": [1]})
    )

    await base_client._get("/flights", {"from": "TPE"})
    await base_client._get("/flights", {"from": "KHH"})

    assert route.call_count == 2


@pytest.mark.parametrize(
    "payload",
    [
        {"status": False, "message": "NO DATA!"},
        {"status": True, "data": []},
        {"status": True, "data": {"itineraries": []}},
        {"status": True, "totalResultCount": 0, "data": {"itineraries": []}},
        {"data": {"results": []}},
    ],
)
@respx.mock
async def test_get_does_not_cache_empty_results(base_client, fake_redis, payload):
    """Kiwi sometimes returns 0 results for a route that has flights; never pin that."""
    route = respx.get(f"{BASE_URL}/flights").mock(return_value=httpx.Response(200, json=payload))

    await base_client._get("/flights", {"from": "TPE"})
    await base_client._get("/flights", {"from": "TPE"})

    assert route.call_count == 2
    assert fake_redis.store == {}


@respx.mock
async def test_get_cache_disabled_when_ttl_zero(base_client, fake_redis):
    from app.clients import rapidapi_base

    rapidapi_base.settings.RAPIDAPI_CACHE_TTL = 0
    route = respx.get(f"{BASE_URL}/flights").mock(
        return_value=httpx.Response(200, json={"status": True, "data": [1]})
    )

    await base_client._get("/flights", {"from": "TPE"})
    await base_client._get("/flights", {"from": "TPE"})

    assert route.call_count == 2


@respx.mock
async def test_get_works_when_redis_is_down(base_client, fake_redis):
    async def boom(*args, **kwargs):
        raise ConnectionError("redis down")

    fake_redis.get = boom
    fake_redis.setex = boom
    respx.get(f"{BASE_URL}/flights").mock(
        return_value=httpx.Response(200, json={"status": True, "data": [1]})
    )

    assert await base_client._get("/flights", {"from": "TPE"}) == {"status": True, "data": [1]}


# --- Quota exhaustion (429) surfaced as QuotaExceededError ---


@pytest.fixture
def blocked_client(base_client):
    from app.clients.rapidapi_base import RapidAPIBaseClient

    RapidAPIBaseClient._blocked_until[HOST] = time.monotonic() + 600
    yield base_client
    RapidAPIBaseClient._blocked_until.pop(HOST, None)


def test_raise_if_quota_exhausted_when_empty_and_source_blocked(blocked_client):
    from app.clients.rapidapi_base import QuotaExceededError, raise_if_quota_exhausted

    with pytest.raises(QuotaExceededError) as exc:
        raise_if_quota_exhausted([], blocked_client)
    assert exc.value.hosts == [HOST]


def test_raise_if_quota_exhausted_keeps_partial_results(blocked_client):
    from app.clients.rapidapi_base import raise_if_quota_exhausted

    raise_if_quota_exhausted([{"price": 1}], blocked_client)  # no raise


def test_raise_if_quota_exhausted_ignores_genuinely_empty_results(base_client):
    from app.clients.rapidapi_base import raise_if_quota_exhausted

    raise_if_quota_exhausted([], base_client)  # no source blocked -> no raise


@respx.mock
async def test_429_then_empty_results_raise(base_client):
    from app.clients.rapidapi_base import (
        QuotaExceededError,
        RapidAPIBaseClient,
        raise_if_quota_exhausted,
    )

    respx.get(f"{BASE_URL}/flights").mock(
        return_value=httpx.Response(
            429, json={"message": "You have exceeded the MONTHLY quota for Requests"}
        )
    )
    try:
        assert await base_client._get("/flights") == {}
        with pytest.raises(QuotaExceededError):
            raise_if_quota_exhausted([], base_client)
    finally:
        RapidAPIBaseClient._blocked_until.pop(HOST, None)
