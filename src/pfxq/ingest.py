"""Intake for raw effect pass descriptor lines.

Every descriptor line is checked against the documented field grammar before it
is admitted: the six segments, a lowercase display name, a known pass kind,
digit-only numbers, an even extent inside the supported envelope and a tap
count plus execution span inside the budget envelope.  A line that fails any of
those checks is dropped and the reason is counted; nothing malformed reaches a
later stage, because the graph is executed verbatim.

A number that does not parse is not turned into zero: the whole line is refused
instead, so an unusable value cannot quietly stand in for a real one.

Intake charges one unit per raw line, plus one unit per admitted effect pass
when the pass is filed into the index (see :mod:`pfxq.index`).  A normal line
therefore costs two units in total.
"""

from __future__ import annotations

import re

from . import Meter

KINDS = ("blur", "bloom", "grade", "flare")

NAME_PATTERN = r"[a-z][a-z0-9_-]{1,15}"
_DIGITS = re.compile(r"[0-9]{1,7}\Z")
_NAME = re.compile(NAME_PATTERN + r"\Z")

WIDTH_MIN, WIDTH_MAX = 128, 7680
HEIGHT_MIN, HEIGHT_MAX = 128, 4320
TAPS_MIN, TAPS_MAX = 200, 80000
SPAN_MIN, SPAN_MAX = 1000, 3600000


def clean_kind(kind):
    """Normalise a pass spelling for display and lookup."""
    return kind.strip().lower()


def _bump(reasons, code):
    reasons[code] = reasons.get(code, 0) + 1


def _even_in_range(text, low, high):
    """True when ``text`` is a canonical integer inside ``[low, high]`` and even."""
    if not _DIGITS.match(text):
        return False
    value = int(text)
    return value % 2 == 0 and low <= value <= high


def _in_range(text, low, high):
    if not _DIGITS.match(text):
        return False
    value = int(text)
    return low <= value <= high


def read_line(line):
    """Return ``(record, None)`` for a good line or ``(None, reason)``."""
    parts = line.strip().split("|")
    if len(parts) != 6:
        return None, "bad_fields"
    name, kind, w_text, h_text, taps_text, span_text = parts
    if not _NAME.match(name):
        return None, "bad_name"
    kind = clean_kind(kind)
    if kind not in KINDS:
        return None, "bad_kind"
    if not (_DIGITS.match(w_text) and _DIGITS.match(h_text)):
        return None, "bad_extent"
    if not (_DIGITS.match(taps_text) and _DIGITS.match(span_text)):
        return None, "bad_number"
    width, height = int(w_text), int(h_text)
    if width % 2 or height % 2:
        return None, "bad_extent"
    if not (WIDTH_MIN <= width <= WIDTH_MAX and HEIGHT_MIN <= height <= HEIGHT_MAX):
        return None, "bad_extent"
    taps, span = int(taps_text), int(span_text)
    if not (TAPS_MIN <= taps <= TAPS_MAX):
        return None, "bad_taps"
    if not (SPAN_MIN <= span <= SPAN_MAX):
        return None, "bad_span"
    return {
        "name": name,
        "pass": kind,
        "w": width,
        "h": height,
        "taps": taps,
        "us": span,
    }, None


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
        record, reason = read_line(line)
        if record is None:
            _bump(reasons, reason)
            continue
        record["id"] = len(records)
        records.append(record)
    return records, reasons
