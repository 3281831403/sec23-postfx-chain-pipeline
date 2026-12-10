"""Request validation and result assembly.

Validation is exact: the request must be a plain dict with exactly the three
documented keys, and every value must have the documented type and range.  A
``bool`` is not an ``int`` here, a tier must be one of the five names, a score
floor must be a plain integer inside ``[0, SCORE_MAX]`` and a limit must be a
plain integer inside ``[0, LIMIT_MAX]``.  An invalid request is refused before
any stage touches it, so it can neither change a counter, a cache entry nor a
serialised payload.

Assembly walks the ranked posting list for the request's 渲染档 only (a pass
posted at a target is guaranteed to feed it).  The list is pre-sorted best
first - ties broken by name - so the walk stops as soon as the score floor is
crossed or the limit is reached.

Work is counted in ranked postings read, so the cost follows the indexed target
rather than the whole library.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = 1000
LIMIT_MAX = 50

_FIELDS = ("tier", "min_score", "limit")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if type(spec) is not dict:
        return False, "bad_spec"
    if set(spec) != set(_FIELDS):
        return False, "bad_keys"
    tier = spec["tier"]
    if not isinstance(tier, str) or tier not in index_mod.TIER_BY_NAME:
        return False, "bad_tier"
    floor = spec["min_score"]
    if not _is_int(floor) or not (0 <= floor <= SCORE_MAX):
        return False, "bad_floor"
    limit = spec["limit"]
    if not _is_int(limit) or not (1 <= limit <= LIMIT_MAX):
        return False, "bad_limit"
    return True, ""


def _hit(record, name, score):
    return {
        "id": record["name"],
        "target": name,
        "score": score,
        "taps": record["taps"],
    }


def run(index, cache, spec, meter=None):
    """Assemble the hits for a request.

    The caller is expected to have validated ``spec``; an invalid spec raises
    ``ValueError`` rather than being silently coerced.
    """
    meter = meter if meter is not None else Meter()
    ok, reason = validate(spec)
    if not ok:
        raise ValueError(reason)

    name = spec["tier"]
    limit = spec["limit"]
    floor = spec["min_score"]
    tier = index_mod.TIER_BY_NAME[name]
    if limit <= 0:
        # Nothing is asked for, so nothing is assembled and no resident is
        # created or disturbed.
        return []

    hits = cache.get(spec)
    if hits is None:
        hits = []
        scores = index.get("scores", {}).get(name)
        ranking = index.get("ranking", {}).get(name)
        rank_scores = index.get("rank_scores", {}).get(name)
        records = index["records"]
        if ranking is not None and rank_scores is not None:
            order = ranking
            ordered_scores = rank_scores
        else:  # a hand-built index without a ranking still works
            order = index["postings"][name]
            ordered_scores = [
                scores[position] if scores is not None else index_mod.score_of(records[position], tier)
                for position in order
            ]
            pairs = sorted(
                zip(order, ordered_scores),
                key=lambda pair: (-pair[1], records[pair[0]]["name"]),
            )
            order = [pair[0] for pair in pairs]
            ordered_scores = [pair[1] for pair in pairs]
        for position, score in zip(order, ordered_scores):
            # The ranking is best first and the floor only grows going down, so
            # the walk stops at the first hit under the floor.
            if score < floor:
                break
            meter.charge(1)
            hits.append(_hit(records[position], name, score))
            if len(hits) >= limit:
                break
        cache.put(spec, hits)
    return [dict(hit) for hit in hits[:limit]]
