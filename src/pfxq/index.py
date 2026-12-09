"""Score estimates and per tier postings.

Every accepted effect pass is filed under each render tier it can feed, so a
request can walk the short, pre-ordered list for its tier instead of the whole
library.  A pass can only be scheduled at a render target no larger than the
extent it was authored at.

The score of a pass at a tier is the percentage of the target taps that reaches
the screen: taps are capped at the tier rate, the taps-per-point unit of the
tier divides them, and the result is clamped to ``SCORE_MAX``.  Postings are
kept in answer order (best score first, name ascending on ties) so an answer is
a prefix of the posting list.

Serialisation writes the structure as compact JSON and compresses it, so the
payload is deterministic: the same index always yields byte-identical output
and a payload read back re-serialises to the same bytes.

One unit is charged per filed effect pass; the per tier placements belong to
the same filing.
"""

from __future__ import annotations

import json
import zlib

from . import Meter

TIERS = (
    {"name": "x256", "w": 256, "h": 144, "rate": 300},
    {"name": "x512", "w": 512, "h": 288, "rate": 680},
    {"name": "x768", "w": 768, "h": 432, "rate": 1150},
    {"name": "x1152", "w": 1152, "h": 648, "rate": 1900},
    {"name": "x1600", "w": 1600, "h": 900, "rate": 3400},
)

TIER_BY_NAME = {tier["name"]: tier for tier in TIERS}

SCORE_MAX = 1000

_MAGIC = "PFX1"


def unit_of(tier):
    """How much taps one score point costs at this target."""
    return max(1, (tier["w"] * tier["h"]) // 37)


def score_of(record, tier):
    """Predicted score for one effect pass at one render tier."""
    unit = unit_of(tier)
    taps = record["taps"] if record["taps"] < tier["rate"] else tier["rate"]
    value = 200 + 6 * ((taps * 1000) // unit)
    if value < 0:
        return 0
    return value if value < SCORE_MAX else SCORE_MAX


def feeds(record, tier):
    """True when the target only has to reduce the source."""
    return record["w"] >= tier["w"] and record["h"] >= tier["h"]


def _structure(records, postings):
    return {
        "records": list(records),
        "tiers": [dict(tier) for tier in TIERS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
    }


def _ordered(records, tier):
    rows = [
        (score_of(record, tier), record["name"], record["id"])
        for record in records
        if feeds(record, tier)
    ]
    rows.sort(key=lambda row: (-row[0], row[1]))
    return [record_id for _, _, record_id in rows]


def build(records, meter=None):
    """File every effect pass under every tier it feeds."""
    meter = meter if meter is not None else Meter()
    for _record in records:
        meter.charge(1)
    postings = {tier["name"]: _ordered(records, tier) for tier in TIERS}
    return _structure(records, postings)


def serialize(index):
    """Write the index out as deterministic bytes."""
    payload = {
        "magic": _MAGIC,
        "records": index["records"],
        "postings": index["postings"],
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return zlib.compress(raw, 9)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(zlib.decompress(data).decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    records = []
    for position, raw in enumerate(payload["records"]):
        record = dict(raw)
        record["id"] = position
        records.append(record)
    postings = {name: [int(record_id) for record_id in ids] for name, ids in payload["postings"].items()}
    return _structure(records, postings)
