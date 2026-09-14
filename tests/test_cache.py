import pytest

from llm_summary_service.cache import TTLCache


@pytest.mark.asyncio
async def test_cache_expires_entries() -> None:
    now = [100.0]
    cache = TTLCache[str](ttl_seconds=10, max_entries=2, clock=lambda: now[0])
    await cache.set("key", "value")

    assert await cache.get("key") == "value"
    now[0] = 111.0
    assert await cache.get("key") is None


@pytest.mark.asyncio
async def test_cache_evicts_least_recently_used_entry() -> None:
    cache = TTLCache[str](ttl_seconds=10, max_entries=2)
    await cache.set("first", "1")
    await cache.set("second", "2")
    assert await cache.get("first") == "1"
    await cache.set("third", "3")

    assert await cache.get("first") == "1"
    assert await cache.get("second") is None
    assert await cache.get("third") == "3"


@pytest.mark.asyncio
async def test_cache_can_be_cleared() -> None:
    cache = TTLCache[str](ttl_seconds=10, max_entries=2)
    await cache.set("key", "value")
    await cache.clear()

    assert await cache.get("key") is None
