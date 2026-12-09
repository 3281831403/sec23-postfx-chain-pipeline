"""Request validation and result assembly.

Validation is strict on purpose: the 后处理链 entry point hands raw requests
over, and a request that names an unknown tier, a non-integer floor or limit,
a floor outside ``0..SCORE_MAX``, a limit outside ``1..LIMIT_MAX`` or any key
other than the three documented ones is refused instead of executed.

A chain request names a render target, a score floor and a cap on how many
passes the caller wants back.

Assembly walks the tier's pre-ordered posting list, which is already sorted best
first with names ascending on ties, collects the hits whose score clears the
floor, and stops as soon as the requested number of passes has been found, so a
floor below the whole list never has to be looked at once the cap is filled.
The stored cache value for the tier and limit is the ordered prefix of the
tier's postings, independent of any floor.

One unit is charged per posting entry examined; a store hit charges nothing.

A request that fails validation raises :class:`ValueError` naming the reason;
no state is touched.
"""

from __future__ import annotations

from . import Meter
from . import index as index_mod

SCORE_MAX = index_mod.SCORE_MAX
LIMIT_MAX = 50

_FIELDS = frozenset(("tier", "min_score", "limit"))


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def validate(spec):
    """Return ``(ok, reason)`` for a request."""
    if not isinstance(spec, dict):
        return False, "bad_spec"
    if set(spec) != _FIELDS:
        return False, "bad_keys"
    if spec["tier"] not in index_mod.TIER_BY_NAME:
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
    """Assemble the hits for a request."""
    meter = meter if meter is not None else Meter()
    ok, reason = validate(spec)
    if not ok:
        raise ValueError(reason)

    name = spec["tier"]
    limit = spec["limit"]
    floor = spec["min_score"]
    tier = index_mod.TIER_BY_NAME[name]
    records = index["records"]

    ordered = cache.get(spec)
    if ordered is None:
        postings = index["postings"][name]
        hits = []
        for record_id in postings[:limit]:
            meter.charge(1)
            record = records[record_id]
            hits.append(_hit(record, name, index_mod.score_of(record, tier)))
        cache.put(spec, hits)
        ordered = hits

    return [dict(hit) for hit in ordered if hit["score"] >= floor]
