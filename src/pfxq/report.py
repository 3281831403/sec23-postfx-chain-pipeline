"""Run summary.

The summary is the only thing most operators look at, so it stays small, flat
and deterministic: counters, the cache hit/miss tally, the index placement
count and the busiest 通道类型 values.  It has no wall clock reading, so
replaying the same batch twice renders byte-identical text.

The summary carries every documented field, and each one is derived from the
state alone.
"""

from __future__ import annotations

import json


def _per_kind(state):
    per_kind = {}
    for record in state["records"]:
        name = record["pass"]
        per_kind[name] = per_kind.get(name, 0) + 1
    return per_kind


def build(state):
    """Collect the counters for a run."""
    stats = state["stats"]
    per_kind = _per_kind(state)
    busiest = sorted(per_kind.items(), key=lambda pair: (-pair[1], pair[0]))[:3]

    accepted = int(stats.get("accepted", 0))
    rejected = int(stats.get("rejected", 0))
    cache = state.get("cache")
    cache_stats = cache.stats() if cache is not None else {"hits": 0, "misses": 0}
    index = state.get("index") or {}
    return {
        "clips": accepted,
        "rejected": rejected,
        "reject_reasons": dict(sorted(stats.get("reject_reasons", {}).items())),
        "total": accepted + rejected,
        "indexed": int(index.get("indexed", 0)),
        "chains": int(stats.get("chains", 0)),
        "hits": int(stats.get("hits", 0)),
        "cache_hits": int(cache_stats.get("hits", 0)),
        "cache_misses": int(cache_stats.get("misses", 0)),
        "top_passes": [[name, count] for name, count in busiest],
        "version": "1",
    }


def render(report):
    """Render a summary as text."""
    return json.dumps(report, indent=1)
