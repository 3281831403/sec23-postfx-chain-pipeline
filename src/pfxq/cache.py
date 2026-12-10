"""Bounded store for assembled effect pass results.

An entry is keyed by the 渲染档, the score floor and the limit - exactly the
three request values that decide which hits a request gets back.  Two requests
that differ in any of those three must never share an entry, or the store would
answer one question with another's answer.

Eviction is least-recently-used and deterministic: the resident touched longest
ago is dropped, and a hit refreshes its position, so a burst of distinct
requests cannot grow the store past its capacity while a working set that fits
stays put.

Values are copied on the way in and on the way out, so neither the caller nor a
later request can mutate a resident result.
"""

from __future__ import annotations


class Cache:
    """A small key/value store with a bounded resident count."""

    def __init__(self, capacity=8):
        self.capacity = max(0, int(capacity))
        self._data = {}
        self._order = []
        self.hits = 0
        self.misses = 0

    @staticmethod
    def key_of(spec):
        return (spec.get("tier"), spec.get("min_score"), spec.get("limit"))

    def get(self, spec):
        key = self.key_of(spec)
        if key in self._data:
            self.hits += 1
            self._order.remove(key)
            self._order.append(key)
            return [dict(hit) for hit in self._data[key]]
        self.misses += 1
        return None

    def put(self, spec, value):
        key = self.key_of(spec)
        stored = [dict(hit) for hit in value]
        if self.capacity <= 0:
            return
        if key in self._data:
            self._order.remove(key)
        elif len(self._data) >= self.capacity and self._order:
            victim = self._order.pop(0)
            self._data.pop(victim, None)
        self._data[key] = stored
        self._order.append(key)

    def stats(self):
        return {"hits": self.hits, "misses": self.misses, "size": len(self._data)}

    def keys(self):
        return list(self._order)
