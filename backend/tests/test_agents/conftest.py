import pytest


@pytest.fixture(autouse=True)
async def setup_database():
    """Override the root setup_database fixture — agent tests don't need a database."""
    yield


@pytest.fixture
def quota_exhausted():
    """Both RapidAPI hosts backing off after a 429; their clients return {} without calling out."""
    import time

    from app.clients.rapidapi_base import RapidAPIBaseClient
    from app.config import settings

    hosts = [settings.RAPIDAPI_KIWI_HOST, settings.RAPIDAPI_GOOGLE_FLIGHTS_HOST]
    for host in hosts:
        RapidAPIBaseClient._blocked_until[host] = time.monotonic() + 600
    yield
    for host in hosts:
        RapidAPIBaseClient._blocked_until.pop(host, None)
