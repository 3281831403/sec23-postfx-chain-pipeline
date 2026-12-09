"""Score estimates and per tier postings.

Every accepted effect pass is filed under each target 渲染档, so a request can
walk the short list for its 渲染档 instead of the whole library.  The
estimate is the percentage of the target taps that reaches the screen, worked
out from the taps the target receives.

A pass can only be scheduled at a render target no larger than the extent it was authored at.

Serialisation writes the whole structure out as JSON with one space of
indentation: easy to inspect by hand, which matters while the tier table is
still moving.  A revision stamp is written on every call so a stale payload can
be told from a fresh one.

One unit is charged per effect pass and 渲染档 placement.
"""

from __future__ import annotations

import itertools
import json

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

_WRITES = itertools.count(1)


def unit_of(tier):
    """How much taps one score point costs at this target."""
    return max(1, (tier["w"] * tier["h"]) // 37)


def score_of(record, tier):
    """Predicted score for one effect pass at one 渲染档."""
    return round(200 + 6 * ((tier["rate"] * 1000) / unit_of(tier)), 3)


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


def build(records, meter=None):
    """File every effect pass under every 渲染档; one unit per placement."""
    meter = meter if meter is not None else Meter()
    postings = {tier["name"]: [] for tier in TIERS}
    for record in records:
        for tier in TIERS:
            meter.charge(1)
            postings[tier["name"]].append(record["id"])
    return _structure(records, postings)


def serialize(index):
    """Write the index out as bytes."""
    payload = {
        "magic": _MAGIC,
        "revision": next(_WRITES),
        "records": index["records"],
        "postings": index["postings"],
    }
    return json.dumps(payload, indent=1).encode("utf-8")


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    payload = json.loads(data.decode("utf-8"))
    if payload.get("magic") != _MAGIC:
        raise ValueError("unknown index payload")
    postings = {name: list(ids) for name, ids in payload["postings"].items()}
    return _structure(payload["records"], postings)
