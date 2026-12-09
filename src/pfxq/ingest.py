"""Intake for raw effect pass descriptor lines.

A descriptor line has six ``|`` separated fields::

    name|kind|w|h|taps|us

The collector upstream is not trusted: a line is accepted only when every
field is well formed and inside the documented envelope, because the graph is
executed verbatim.  Anything else is dropped and accounted under a short
reason code.

Each raw line is charged one unit for the split; the index charges one more
unit for every accepted pass it files.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ("blur", "bloom", "grade", "flare")

NAME_RE = re.compile(r"[a-z][a-z0-9_-]{1,15}\Z")
DIGITS_RE = re.compile(r"[0-9]{1,7}\Z")

W_MIN, W_MAX = 128, 7680
H_MIN, H_MAX = 128, 4320
TAPS_MIN, TAPS_MAX = 200, 80000
US_MIN, US_MAX = 1000, 3600000


def clean_kind(kind):
    """Normalise a pass spelling for display."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def parse_lines(lines, meter=None):
    """Split raw lines into records.

    Returns ``(records, reasons)``.  ``reasons`` maps a short code to the number
    of lines dropped for it; ids are assigned in acceptance order starting at 0.
    """
    meter = meter if meter is not None else Meter()
    records = []
    reasons = {}
    for line in lines:
        meter.charge(1)
        text = line.strip()
        parts = text.split("|")
        if len(parts) != 6:
            _bump(reasons, "bad_fields")
            continue
        name, kind, w_text, h_text, taps_text, us_text = parts

        if not NAME_RE.match(name):
            _bump(reasons, "bad_name")
            continue
        kind = clean_kind(kind)
        if kind not in KINDS:
            _bump(reasons, "bad_kind")
            continue
        if not (
            DIGITS_RE.match(w_text)
            and DIGITS_RE.match(h_text)
            and DIGITS_RE.match(taps_text)
            and DIGITS_RE.match(us_text)
        ):
            _bump(reasons, "bad_number")
            continue

        width = int(w_text)
        height = int(h_text)
        taps = int(taps_text)
        span = int(us_text)
        if width % 2 or height % 2:
            _bump(reasons, "bad_extent")
            continue
        if not (W_MIN <= width <= W_MAX and H_MIN <= height <= H_MAX):
            _bump(reasons, "bad_extent")
            continue
        if not (TAPS_MIN <= taps <= TAPS_MAX):
            _bump(reasons, "bad_taps")
            continue
        if not (US_MIN <= span <= US_MAX):
            _bump(reasons, "bad_span")
            continue

        records.append(
            {
                "id": len(records),
                "name": name,
                "pass": kind,
                "w": width,
                "h": height,
                "taps": taps,
                "us": span,
            }
        )
    return records, reasons
