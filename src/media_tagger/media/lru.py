"""A least-recently-used cache bounded by total cost (bytes, usually) rather than entry count."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Generic, TypeVar

K = TypeVar("K", bound=Hashable)
V = TypeVar("V")


class LruCache(Generic[K, V]):
    """Evicts the least recently used entries once their total cost exceeds ``budget``.

    An entry costing more than the whole budget is not kept at all: storing it would evict
    everything else and then itself.
    """

    def __init__(self, budget: int, cost: Callable[[V], int]) -> None:
        self.budget = budget
        self.total = 0
        self._cost = cost
        self._entries: OrderedDict[K, tuple[V, int]] = OrderedDict()

    def __contains__(self, key: K) -> bool:
        return key in self._entries

    def __len__(self) -> int:
        return len(self._entries)

    def get(self, key: K) -> V | None:
        entry = self._entries.get(key)
        if entry is None:
            return None
        self._entries.move_to_end(key)
        return entry[0]

    def put(self, key: K, value: V) -> None:
        self.discard(key)
        cost = self._cost(value)
        if cost > self.budget:
            return
        self._entries[key] = (value, cost)
        self.total += cost
        while self.total > self.budget:
            _, (_, evicted) = self._entries.popitem(last=False)
            self.total -= evicted

    def discard(self, key: K) -> None:
        entry = self._entries.pop(key, None)
        if entry is not None:
            self.total -= entry[1]

    def clear(self) -> None:
        self._entries.clear()
        self.total = 0
