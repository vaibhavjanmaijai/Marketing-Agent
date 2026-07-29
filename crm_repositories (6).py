"""
Redis-backed implementation of CachePort.

VERIFICATION NOTE: requires the `redis` package (redis-py with asyncio
support, i.e. `redis.asyncio`), which is not installable in this sandbox
(no network access). Written against the documented redis-py 5.x asyncio
API and reviewed by hand; not executed. The interface contract this
implements (CachePort) IS executed and tested - see
tests/unit/application/* which run against InMemoryCache, the in-memory
twin of this adapter. Swapping this in for InMemoryCache requires no
change to any use case, by construction.
"""
from __future__ import annotations

from redis.asyncio import Redis

from src.application.interfaces import CachePort


class RedisCache(CachePort):
    """
    Thin wrapper over redis.asyncio.Redis. Deliberately does not add
    retry/circuit-breaker logic here - that belongs at the call site
    (use cases already treat cache failures as non-fatal where it matters,
    e.g. ChatOrchestrationUseCase's RAG retrieval catches broad exceptions
    around vector-store calls; the same pattern applies to any cache read
    a use case treats as an optimization rather than a requirement).
    """

    def __init__(self, redis_client: Redis) -> None:
        self._redis = redis_client

    @staticmethod
    def from_url(url: str, **kwargs) -> "RedisCache":
        """
        `url` format: redis://[:password]@host:port/db or
        rediss://... for TLS (use rediss:// for managed Redis providers
        like AWS ElastiCache/Upstash that require TLS in transit).
        """
        client = Redis.from_url(url, decode_responses=True, **kwargs)
        return RedisCache(client)

    async def get(self, key: str) -> str | None:
        return await self._redis.get(key)

    async def set(self, key: str, value: str, ttl_seconds: int | None = None) -> None:
        if ttl_seconds is not None:
            await self._redis.set(key, value, ex=ttl_seconds)
        else:
            await self._redis.set(key, value)

    async def delete(self, key: str) -> None:
        await self._redis.delete(key)

    async def increment(self, key: str, ttl_seconds: int | None = None) -> int:
        """
        Uses a pipeline (INCR + EXPIRE only on first creation) so the TTL
        is set exactly once when the counter is created, not reset on
        every increment - matching InMemoryCache's semantics where the
        window starts at first increment and doesn't get pushed out by
        subsequent calls within that window. Without NX-style guarding on
        the EXPIRE, every increment would reset the rate-limit window,
        which would make the brute-force lockout in LoginUseCase
        ineffective (an attacker hitting it steadily would never trip
        the threshold within a fixed window).
        """
        async with self._redis.pipeline(transaction=True) as pipe:
            await pipe.incr(key)
            results = await pipe.execute()
        new_value = results[0]

        if new_value == 1 and ttl_seconds is not None:
            await self._redis.expire(key, ttl_seconds)

        return new_value

    async def exists(self, key: str) -> bool:
        result = await self._redis.exists(key)
        return result > 0

    async def set_if_not_exists(self, key: str, value: str, ttl_seconds: int) -> bool:
        # SET key value NX EX ttl - atomic at the Redis level, exactly the
        # primitive needed for idempotency keys / distributed locks.
        result = await self._redis.set(key, value, nx=True, ex=ttl_seconds)
        return bool(result)

    async def close(self) -> None:
        await self._redis.close()
