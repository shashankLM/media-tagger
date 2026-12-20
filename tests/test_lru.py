from __future__ import annotations

from media_tagger.media.lru import LruCache


def _cache(budget: int = 10) -> LruCache[str, str]:
    return LruCache(budget, len)


def test_the_least_recently_used_entry_goes_first() -> None:
    cache = _cache()
    cache.put("a", "aaaa")
    cache.put("b", "bbbb")
    assert cache.get("a") == "aaaa"
    cache.put("c", "cccc")
    assert "b" not in cache
    assert ("a" in cache, "c" in cache) == (True, True)
    assert cache.total == 8


def test_replacing_an_entry_updates_the_total() -> None:
    cache = _cache()
    cache.put("a", "aaaa")
    cache.put("a", "aa")
    assert (len(cache), cache.total) == (1, 2)


def test_an_entry_larger_than_the_budget_is_not_kept() -> None:
    cache = _cache()
    cache.put("a", "aaaa")
    cache.put("huge", "x" * 11)
    assert "huge" not in cache
    assert cache.get("a") == "aaaa"


def test_discard_and_clear() -> None:
    cache = _cache()
    cache.put("a", "aaaa")
    cache.put("b", "bb")
    cache.discard("a")
    cache.discard("missing")
    assert (len(cache), cache.total) == (1, 2)
    cache.clear()
    assert (len(cache), cache.total) == (0, 0)
