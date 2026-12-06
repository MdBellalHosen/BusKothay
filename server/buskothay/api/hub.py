"""Fan-out of live bus updates to viewers.

``InMemoryHub`` is enough for one server process. ``RedisHub`` publishes the
same updates on Redis pub/sub channels, so several API processes (or other
services such as the admin dashboard) can serve viewers from one pipeline.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import AsyncIterator, Protocol

CHANNEL = "buskothay:route:{}"
LATEST_KEY = "buskothay:route:{}:latest"


class Hub(Protocol):
    def has_subscribers(self, route_id: str) -> bool: ...

    async def publish(self, route_id: str, payload: str) -> None: ...

    def subscribe(self, route_id: str): ...  # async context manager yielding an async iterator of str

    async def close(self) -> None: ...


class InMemoryHub:
    def __init__(self, queue_size: int = 8) -> None:
        self._subs: dict[str, set[asyncio.Queue[str]]] = defaultdict(set)
        self._queue_size = queue_size

    def has_subscribers(self, route_id: str) -> bool:
        return bool(self._subs.get(route_id))

    async def publish(self, route_id: str, payload: str) -> None:
        for q in list(self._subs.get(route_id, ())):
            if q.full():  # slow viewer: drop its oldest update, keep the newest
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(payload)

    @asynccontextmanager
    async def subscribe(self, route_id: str) -> AsyncIterator[AsyncIterator[str]]:
        q: asyncio.Queue[str] = asyncio.Queue(maxsize=self._queue_size)
        self._subs[route_id].add(q)

        async def messages() -> AsyncIterator[str]:
            while True:
                yield await q.get()

        try:
            yield messages()
        finally:
            self._subs[route_id].discard(q)

    async def close(self) -> None:
        self._subs.clear()


class RedisHub:
    def __init__(self, url: str) -> None:
        import redis.asyncio as redis  # optional dependency

        self._r = redis.from_url(url, decode_responses=True)

    def has_subscribers(self, route_id: str) -> bool:
        return True  # viewers may be connected to another process

    async def publish(self, route_id: str, payload: str) -> None:
        await self._r.set(LATEST_KEY.format(route_id), payload, ex=120)
        await self._r.publish(CHANNEL.format(route_id), payload)

    @asynccontextmanager
    async def subscribe(self, route_id: str) -> AsyncIterator[AsyncIterator[str]]:
        pubsub = self._r.pubsub()
        channel = CHANNEL.format(route_id)
        await pubsub.subscribe(channel)

        async def messages() -> AsyncIterator[str]:
            async for msg in pubsub.listen():
                if msg.get("type") == "message":
                    yield msg["data"]

        try:
            yield messages()
        finally:
            with contextlib.suppress(Exception):  # connection may already be gone
                await pubsub.unsubscribe(channel)
                closer = getattr(pubsub, "aclose", None) or pubsub.close
                await closer()

    async def close(self) -> None:
        closer = getattr(self._r, "aclose", None) or self._r.close
        await closer()


def make_hub(redis_url: str | None) -> InMemoryHub | RedisHub:
    return RedisHub(redis_url) if redis_url else InMemoryHub()
