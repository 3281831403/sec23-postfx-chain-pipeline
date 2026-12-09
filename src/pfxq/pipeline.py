"""End to end wiring.

``build`` turns a batch of descriptor lines into the state every later call works
against; ``plan`` answers one request; ``summarize`` and ``text`` expose the run
summary.

The pass batch is taken in once and every later chain request works against the
same resolved structure.

Intake is one pass over the lines: the batch is split and validated in place, so
a very large batch never has to be materialised twice, which keeps the intake
cost proportional to the number of lines rather than to the number of tiers.
"""

from __future__ import annotations

from . import Meter
from . import cache as cache_mod
from . import index as index_mod
from . import ingest as ingest_mod
from . import query as query_mod
from . import report as report_mod

DEFAULT_CAPACITY = 8


def build(lines, capacity=DEFAULT_CAPACITY, meter=None):
    """Build the state for a batch of descriptor lines."""
    meter = meter if meter is not None else Meter()
    records, reasons = ingest_mod.parse_lines(lines, meter=meter)
    for position, record in enumerate(records):
        record["id"] = position
    index_obj = index_mod.build(records, meter=meter)
    return {
        "capacity": capacity,
        "records": records,
        "index": index_obj,
        "cache": cache_mod.Cache(capacity),
        "meter": Meter(),
        "stats": {
            "accepted": len(records),
            "rejected": sum(reasons.values()),
            "reject_reasons": reasons,
            "chains": 0,
            "hits": 0,
        },
    }


def plan(state, spec):
    """Answer one request; ``{"ok": bool, ...}``."""
    try:
        hits = query_mod.run(state["index"], state["cache"], spec, meter=state["meter"])
    except ValueError as exc:
        return {"ok": False, "reason": str(exc), "hits": []}
    state["stats"]["chains"] += 1
    state["stats"]["hits"] += len(hits)
    return {"ok": True, "hits": hits}


def summarize(state):
    """Return the run summary for a state."""
    return report_mod.build(state)


def text(state):
    """Return the rendered run summary for a state."""
    return report_mod.render(report_mod.build(state))
