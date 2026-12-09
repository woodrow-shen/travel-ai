import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.clients.kiwi_client import KiwiClient
from app.db import async_session
from app.models import PriceHistory, Subscription, SubscriptionType
from app.notifier import DealItem, check_and_send_deal_digests

logger = logging.getLogger(__name__)

# Home airports to search deals from (Taiwan defaults)
DEFAULT_ORIGINS = ["TPE", "KHH"]


async def _gather_deals_from_history(db) -> list[DealItem]:
    """Find the best recent deals from price_history (last 24 hours)."""
    since = datetime.now(UTC) - timedelta(hours=24)
    stmt = (
        select(PriceHistory)
        .where(PriceHistory.created_at >= since)
        .order_by(PriceHistory.price_amount.asc())
        .limit(50)
    )
    result = await db.execute(stmt)
    rows = result.scalars().all()

    deals: list[DealItem] = []
    seen: set[tuple[str, str]] = set()
    for row in rows:
        key = (row.origin, row.destination)
        if key in seen:
            continue
        seen.add(key)
        deals.append(
            DealItem(
                origin=row.origin,
                destination=row.destination,
                airline=row.airline or "",
                departure_date=str(row.departure_date),
                price=row.price_amount,
                currency=row.price_currency,
            )
        )
    return deals


async def _gather_deals_from_kiwi(kiwi: KiwiClient) -> list[DealItem]:
    """Fetch the cheapest deals from Kiwi /deals/search for each default origin.

    Replaces the Amadeus inspiration search (Amadeus Self-Service shut down 2026-07).
    Prices come back in TWD (``currency=TWD``), so no conversion is needed.
    """
    deals: list[DealItem] = []

    for origin in DEFAULT_ORIGINS:
        try:
            results = await kiwi.search_deals(origin)
        except Exception:
            logger.exception("Kiwi deals search failed for %s", origin)
            continue
        for item in results[:10]:
            dest = item.get("destination") or {}
            try:
                price = float((item.get("price") or {}).get("amount") or 0)
            except (TypeError, ValueError):
                continue
            if price <= 0:
                continue
            deals.append(
                DealItem(
                    origin=origin,
                    destination=dest.get("code") or dest.get("legacyId") or "",
                    airline="",
                    departure_date=(item.get("departureDate") or "")[:10],
                    price=price,
                    currency="TWD",
                    tags=["deal"],
                )
            )

    return deals


async def generate_deal_digest():
    """Generate and send daily/weekly deal digest emails."""
    logger.info("Generating deal digest...")

    kiwi = KiwiClient()

    try:
        async with async_session() as db:
            # Check if there are any active deal_digest subscriptions
            stmt = (
                select(Subscription)
                .where(
                    Subscription.type == SubscriptionType.DEAL_DIGEST,
                    Subscription.is_active.is_(True),
                )
                .limit(1)
            )
            result = await db.execute(stmt)
            if not result.scalar_one_or_none():
                logger.info("No active deal digest subscriptions.")
                return

            # Gather deals from two sources
            history_deals = await _gather_deals_from_history(db)
            kiwi_deals = await _gather_deals_from_kiwi(kiwi)

            # Merge and deduplicate, sort by price
            all_deals = history_deals + kiwi_deals
            all_deals.sort(key=lambda d: d.price)

            if not all_deals:
                logger.info("No deals found for digest.")
                return

            # Send digests
            sent = await check_and_send_deal_digests(db, all_deals)
            await db.commit()

            logger.info(
                "Deal digest complete. %d deals, %d digests sent.",
                len(all_deals),
                sent,
            )

    except Exception:
        logger.exception("Deal digest generation failed")
    finally:
        await kiwi.close()
