"""End to end wiring.

``build`` turns a batch of descriptor lines into the state every later call
works against; ``plan`` answers one request; ``summarize`` and ``text`` expose
the run summary.

The batch is taken in once.  Intake splits the whole batch in a single pass and
charges one unit per raw line; accepted passes are then filed into the index,
which charges one unit per pass and one per posting.  Every later chain request
works against the same resolved structure.

``plan`` validates a request before it reaches any stage.  A valid request adds
one chain and the returned hit count; an invalid one returns
``{"ok": False, "reason": ...}`` and leaves every counter, cache entry and
payload untouched.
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
    lines = list(lines)
    records, reasons = ingest_mod.parse_lines(lines, meter=meter)
    index_obj = index_mod.build(records, meter=meter)
    return {
        "capacity": capacity,
        "records": records,
        "index": index_obj,
        "cache": cache_mod.Cache(capacity),
        "meter": Meter(),
        "stats": {
            "accepted": len(records),
            "rejected": len(lines) - len(records),
            "reject_reasons": reasons,
            "chains": 0,
            "hits": 0,
        },
    }


def plan(state, spec):
    """Answer one request; ``{"ok": bool, ...}``."""
    ok, reason = query_mod.validate(spec)
    if not ok:
        return {"ok": False, "reason": reason}
    hits = query_mod.run(state["index"], state["cache"], spec, meter=state["meter"])
    state["stats"]["chains"] += 1
    state["stats"]["hits"] += len(hits)
    return {"ok": True, "hits": hits}


def summarize(state):
    """Return the run summary for a state."""
    return report_mod.build(state)


def text(state):
    """Return the rendered run summary for a state."""
    return report_mod.render(report_mod.build(state))
