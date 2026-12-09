from __future__ import annotations

import hashlib
import json
import logging
import time

import httpx

from app.config import settings
from app.db.redis import redis_client

logger = logging.getLogger(__name__)

# How long to back off after a 429 (seconds). Default: 1 hour.
_BACKOFF_SECONDS = 3600


class QuotaExceededError(Exception):
    """A search came back empty because RapidAPI sources are backing off after a 429.

    On the free plans a 429 almost always means the monthly quota is used up, so
    an empty answer would wrongly look like "no flights/hotels found".
    """

    def __init__(self, hosts: list[str]):
        self.hosts = list(hosts)
        super().__init__(f"RapidAPI quota exhausted: {', '.join(self.hosts)}")


def raise_if_quota_exhausted(results: object, *clients: RapidAPIBaseClient) -> None:
    """Raise QuotaExceededError when ``results`` is empty and any source is blocked.

    Partial results (one source still working) are returned as usual.
    """
    if results:
        return
    blocked = [c._host for c in clients if c._is_blocked()]
    if blocked:
        raise QuotaExceededError(blocked)


def _has_results(payload: dict) -> bool:
    """False for error/empty payloads, which must not be cached.

    Kiwi sometimes returns 0 itineraries for routes that do have flights, so an
    empty answer is retried on the next request instead of being pinned.
    """
    if not payload or payload.get("status") is False:
        return False
    if payload.get("totalResultCount") == 0:
        return False
    data = payload.get("data")
    if not data:
        return False
    if isinstance(data, dict):
        for key in ("itineraries", "results", "topFlights", "hotels"):
            if key in data and not data[key] and not data.get("otherFlights"):
                return False
    return True


class RapidAPIBaseClient:
    """Base client for all RapidAPI services."""

    # Class-level 429 tracking: {host: resume_timestamp}
    _blocked_until: dict[str, float] = {}

    def __init__(self, base_url: str, host: str):
        self._client = httpx.AsyncClient(base_url=base_url, timeout=30.0)
        self._host = host
        self._headers = {
            "x-rapidapi-key": settings.RAPIDAPI_KEY,
            "x-rapidapi-host": host,
        }

    def _is_blocked(self) -> bool:
        until = self._blocked_until.get(self._host, 0)
        if time.monotonic() < until:
            return True
        return False

    def _mark_blocked(self, detail: str = "") -> None:
        self._blocked_until[self._host] = (
            time.monotonic() + _BACKOFF_SECONDS
        )
        # The body says whether it is the monthly quota or a per-second limit
        logger.warning(
            "RapidAPI %s hit 429, backing off for %ds: %s",
            self._host,
            _BACKOFF_SECONDS,
            detail,
        )

    def _cache_key(self, path: str, params: dict | None) -> str:
        raw = json.dumps(params or {}, sort_keys=True, default=str)
        digest = hashlib.sha256(f"{self._host}{path}?{raw}".encode()).hexdigest()[:32]
        return f"rapidapi:{self._host}:{digest}"

    async def _get(self, path: str, params: dict | None = None) -> dict:
        """GET with a Redis response cache (``RAPIDAPI_CACHE_TTL`` seconds, 0 = off).

        The free plans allow only ~110-120 requests/month, so identical requests
        (same host, path and params) within the TTL are served from Redis.
        """
        ttl = settings.RAPIDAPI_CACHE_TTL
        cache_key = self._cache_key(path, params) if ttl else ""
        if cache_key:
            try:
                cached = await redis_client.get(cache_key)
                if cached:
                    return json.loads(cached)
            except Exception:
                logger.debug("RapidAPI cache read failed", exc_info=True)

        data = await self._fetch(path, params)

        if cache_key and _has_results(data):
            try:
                await redis_client.setex(cache_key, ttl, json.dumps(data))
            except Exception:
                logger.debug("RapidAPI cache write failed", exc_info=True)
        return data

    async def _fetch(self, path: str, params: dict | None = None) -> dict:
        if self._is_blocked():
            logger.debug("RapidAPI %s skipped (quota backoff)", self._host)
            return {}
        try:
            resp = await self._client.get(
                path, params=params, headers=self._headers
            )
            if resp.status_code == 429:
                self._mark_blocked(resp.text[:200])
                return {}
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError:
            logger.exception("RapidAPI GET %s failed", path)
            return {}
        except Exception:
            logger.exception("RapidAPI GET %s failed", path)
            return {}

    async def _post(self, path: str, json: dict | None = None) -> dict:
        if self._is_blocked():
            logger.debug("RapidAPI %s skipped (quota backoff)", self._host)
            return {}
        try:
            resp = await self._client.post(
                path, json=json, headers=self._headers
            )
            if resp.status_code == 429:
                self._mark_blocked()
                return {}
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError:
            logger.exception("RapidAPI POST %s failed", path)
            return {}
        except Exception:
            logger.exception("RapidAPI POST %s failed", path)
            return {}

    async def close(self):
        await self._client.aclose()
