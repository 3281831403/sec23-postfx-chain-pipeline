"""Bounded store for assembled effect pass results.

The key of an entry is the render tier and the limit: the two things that
decide how long a filtered result list may be.  The score floor narrows a list
further, so the stored value is the full ordered posting prefix of the tier,
kept independent of any floor -- a store hit can therefore answer for every
floor without ever handing back a stale, floor-specific list.

When the store is full the least recently used resident is dropped so a burst
of distinct requests cannot grow it without bound.  Eviction is deterministic:
the same request sequence always leaves the same residents.

Values are handed back exactly as they were stored.
"""

from __future__ import annotations

from collections import OrderedDict


class Cache:
    """A small key/value store with a bounded resident count."""

    __slots__ = ("capacity", "_data", "hits", "misses")

    def __init__(self, capacity=8):
        self.capacity = max(0, int(capacity))
        self._data = OrderedDict()
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec.get("tier"), spec.get("limit"))

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            self._data.move_to_end(key)
            return self._data[key]
        self.misses += 1
        return None

    def put(self, spec, value):
        key = self.key_of(spec)
        if self.capacity == 0:
            return
        if key in self._data:
            self._data.move_to_end(key)
            self._data[key] = value
            return
        while len(self._data) >= self.capacity:
            self._data.popitem(last=False)
        self._data[key] = value

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._data)
