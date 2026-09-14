"""Concurrency-safe in-memory TTL cache."""

import asyncio
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Callable, Generic, Optional, TypeVar

ValueT = TypeVar("ValueT")


@dataclass(frozen=True)
class _CacheEntry(Generic[ValueT]):
    value: ValueT
    expires_at: float


class TTLCache(Generic[ValueT]):
    """Bounded process-local cache with lazy expiration and LRU eviction."""

    def __init__(
        self,
        ttl_seconds: float,
        max_entries: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._clock = clock
        self._entries: OrderedDict[str, _CacheEntry[ValueT]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> Optional[ValueT]:
        async with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            if entry.expires_at <= self._clock():
                del self._entries[key]
                return None
            self._entries.move_to_end(key)
            return entry.value

    async def set(self, key: str, value: ValueT) -> None:
        async with self._lock:
            self._entries[key] = _CacheEntry(
                value=value,
                expires_at=self._clock() + self._ttl_seconds,
            )
            self._entries.move_to_end(key)
            while len(self._entries) > self._max_entries:
                self._entries.popitem(last=False)

    async def clear(self) -> None:
        async with self._lock:
            self._entries.clear()
