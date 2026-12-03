from __future__ import annotations

from app.services.cache import TTLCache


def test_cache_evicts_least_recently_used_item():
    cache = TTLCache[str](max_size=2, ttl_seconds=60)
    cache.set("a", "A")
    cache.set("b", "B")

    assert cache.get("a") == "A"
    cache.set("c", "C")

    assert cache.get("a") == "A"
    assert cache.get("b") is None
    assert cache.get("c") == "C"


def test_cache_expires_after_ttl(monkeypatch):
    current_time = [100.0]
    monkeypatch.setattr(
        "app.services.cache.time.monotonic", lambda: current_time[0]
    )
    cache = TTLCache[str](max_size=2, ttl_seconds=10)
    cache.set("key", "value")

    current_time[0] = 110.0
    assert cache.get("key") == "value"

    current_time[0] = 111.0
    assert cache.get("key") is None


def test_cache_clear_removes_all_values():
    cache = TTLCache[int](max_size=2, ttl_seconds=60)
    cache.set("a", 1)

    cache.clear()

    assert cache.get("a") is None
