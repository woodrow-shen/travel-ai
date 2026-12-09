from app.tasks.price_scan import scan_prices
from app.tasks.deal_digest import generate_deal_digest
from app.tasks.cleanup import cleanup_expired_data


async def test_scan_prices_runs():
    """Smoke test: scan_prices should run without error."""
    await scan_prices()


async def test_generate_deal_digest_runs():
    """Smoke test: generate_deal_digest should run without error."""
    await generate_deal_digest()


async def test_cleanup_runs():
    """Smoke test: cleanup should run without error."""
    await cleanup_expired_data()


async def test_gather_deals_from_kiwi_builds_deal_items():
    import json
    from pathlib import Path
    from unittest.mock import AsyncMock

    from app.tasks.deal_digest import DEFAULT_ORIGINS, _gather_deals_from_kiwi

    real = json.loads((Path(__file__).parent / "fixtures" / "kiwi_deals.json").read_text())
    kiwi = AsyncMock()
    kiwi.search_deals = AsyncMock(return_value=real["deals"]["data"]["itineraries"])

    deals = await _gather_deals_from_kiwi(kiwi)

    assert kiwi.search_deals.await_count == len(DEFAULT_ORIGINS)
    first = deals[0]
    assert first.destination == "CJU"
    assert first.price == 4577.0
    assert first.currency == "TWD"
    assert first.departure_date == "2026-12-21"
    assert first.tags == ["deal"]


async def test_gather_deals_from_kiwi_survives_failure():
    from unittest.mock import AsyncMock

    from app.tasks.deal_digest import _gather_deals_from_kiwi

    kiwi = AsyncMock()
    kiwi.search_deals = AsyncMock(side_effect=RuntimeError("down"))
    assert await _gather_deals_from_kiwi(kiwi) == []
