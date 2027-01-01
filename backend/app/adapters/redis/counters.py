"""Redis (Valkey) adapter for the Counters port, using redis-py's asyncio client.

Every call has a short time limit (CLAUDE.md rule 37). Any Redis error becomes
CountersUnavailableError, which the API answers with 503.
"""

from __future__ import annotations

import redis.asyncio as redis_client
from redis.exceptions import RedisError

from app.core.ports import Counters, CountersUnavailableError

TIMEOUT_S = 1.0  # counters are tiny; a slow answer means Redis is in trouble


class RedisCounters(Counters):
    """Counters in Redis. The client connects on first use, not when it is built."""

    def __init__(self, url: str) -> None:
        self._client = redis_client.from_url(
            url,
            socket_timeout=TIMEOUT_S,
            socket_connect_timeout=TIMEOUT_S,
            decode_responses=True,
        )

    async def increment_metrics(self, values: dict[str, int], ttl: int) -> None:
        try:
            async with self._client.pipeline(transaction=True) as pipe:
                for key, value in values.items():
                    pipe.incrby(key, value)
                    pipe.expire(key, ttl, nx=True)
                await pipe.execute()
        except RedisError as exc:
            raise CountersUnavailableError("redis") from exc

    async def read_metrics(self, keys: list[str]) -> list[int]:
        try:
            return [int(value or 0) for value in await self._client.mget(keys)]
        except (RedisError, ValueError) as exc:
            raise CountersUnavailableError("redis") from exc

    async def add_one(self, key: str, expire_after_s: int) -> int:
        try:
            # One round trip: add 1, and set the expiry only if the key has none yet.
            async with self._client.pipeline(transaction=True) as pipe:
                pipe.incr(key)
                pipe.expire(key, expire_after_s, nx=True)
                value, _ = await pipe.execute()
        except RedisError as exc:
            raise CountersUnavailableError("redis") from exc
        return int(value)

    async def take_one_back(self, key: str) -> None:
        try:
            value = await self._client.decr(key)
            if value < 0:  # a refund for a key that had already expired
                await self._client.set(key, 0, keepttl=True)
        except RedisError as exc:
            raise CountersUnavailableError("redis") from exc

    async def get(self, key: str) -> int:
        try:
            value = await self._client.get(key)
        except RedisError as exc:
            raise CountersUnavailableError("redis") from exc
        return int(value) if value is not None else 0

    async def ping(self) -> None:
        try:
            await self._client.ping()
        except RedisError as exc:
            raise CountersUnavailableError("redis") from exc

    async def close(self) -> None:
        await self._client.aclose()
