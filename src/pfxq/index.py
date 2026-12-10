"""Score estimates and per tier postings.

Every accepted effect pass is filed under each 渲染档 it can actually be
scheduled at: a pass can only run at a render target no larger than the extent
it was authored at, so a pass is never posted to a target it cannot feed.  A
request then walks the short posting list for its 渲染档 instead of the whole
library.

The score is the percentage of the target taps that reaches the screen, worked
out from the taps the target receives.  The tap count is clamped to the target
rate and the result is clamped to ``[0, SCORE_MAX]``.

Serialisation is a compact, self describing payload: one column per record
field, packed bit-wise and compressed.  It is deterministic - no revision
counter, no wall clock - so the same index always writes the same bytes and a
round trip reproduces them exactly.

Build charges one unit per admitted pass; filing it under every tier it can
feed (and ranking each posting list) is part of that same unit.
"""

from __future__ import annotations

import bz2
import struct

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

_MAGIC = b"PFX1"


def unit_of(tier):
    """How much taps one score point costs at this target."""
    return max(1, (tier["w"] * tier["h"]) // 37)


def _score_from_taps(taps, tier):
    rate = tier["rate"] if taps >= tier["rate"] else taps
    return min(SCORE_MAX, max(0, 200 + 6 * ((rate * 1000) // unit_of(tier))))


def score_of(record, tier):
    """Predicted score for one effect pass at one 渲染档."""
    return _score_from_taps(record["taps"], tier)


def feeds(record, tier):
    """True when the target only has to reduce the source."""
    return record["w"] >= tier["w"] and record["h"] >= tier["h"]


def _structure(records, postings):
    scores = {
        tier["name"]: [score_of(record, tier) for record in records] for tier in TIERS
    }
    ranking = {}
    rank_scores = {}
    for tier in TIERS:
        name = tier["name"]
        tier_scores = scores[name]
        order = sorted(postings[name], key=lambda position: (-tier_scores[position], records[position]["name"]))
        ranking[name] = order
        rank_scores[name] = [tier_scores[position] for position in order]
    return {
        "records": list(records),
        "tiers": [dict(tier) for tier in TIERS],
        "postings": postings,
        "indexed": sum(len(ids) for ids in postings.values()),
        "scores": scores,
        "ranking": ranking,
        "rank_scores": rank_scores,
    }


def build(records, meter=None):
    """File every effect pass under the tiers it can feed.

    One unit is charged per admitted pass; filing a pass under the tiers it
    can feed is part of that unit, so the cost follows the intake rather than
    the number of target sizes.
    """
    meter = meter if meter is not None else Meter()
    meter.charge(len(records))
    postings = {tier["name"]: [] for tier in TIERS}
    for record in records:
        for tier in TIERS:
            if feeds(record, tier):
                postings[tier["name"]].append(record["id"])
    return _structure(records, postings)


# --- payload encoding -------------------------------------------------------
#
# Layout, before compression:
#
#   b"PFX1"                        magic
#   u8                              field count
#   per field: u8 len + utf-8 name  field names
#   per field: u8 width             bits per value in that column
#   per column:
#       present bitmap              (bit per record, 1 = value stored)
#       packed values               (width bits each, little endian bit order)
#
# Strings are encoded as indexes into a per-column table of distinct values,
# which narrows their bit width; extents share one table so width and height
# stay correlated.  Every value round-trips exactly.


def _bit_width(count):
    if count <= 1:
        return 0
    return (count - 1).bit_length()


def _pack(values, width):
    out = bytearray()
    if width == 0:
        return bytes(out)
    acc = 0
    bits = 0
    for value in values:
        acc |= int(value) << bits
        bits += width
        while bits >= 8:
            out.append(acc & 0xFF)
            acc >>= 8
            bits -= 8
    if bits:
        out.append(acc & 0xFF)
    return bytes(out)


def _unpack(blob, width, count):
    if width == 0:
        return [0] * count
    out = []
    acc = 0
    bits = 0
    pos = 0
    for _ in range(count):
        while bits < width:
            acc |= blob[pos] << bits
            pos += 1
            bits += 8
        out.append(acc & ((1 << width) - 1))
        acc >>= width
        bits -= width
    return out


def _columns(index):
    records = index["records"]
    names = [record["name"] for record in records]
    kinds = [record["pass"] for record in records]
    extents = [(record["w"], record["h"]) for record in records]
    taps = [record["taps"] for record in records]
    spans = [record["us"] for record in records]

    extent_table = list(dict.fromkeys(extents))
    columns = [
        ("name", names, list(dict.fromkeys(names))),
        ("pass", kinds, list(dict.fromkeys(kinds))),
        ("extent", extents, extent_table),
        ("taps", taps, None),
        ("us", spans, None),
    ]
    return columns


def serialize(index):
    """Write the index out as bytes."""
    columns = _columns(index)
    records = index["records"]

    header = bytearray(_MAGIC)
    header.append(len(columns))
    for name, _values, _table in columns:
        raw = name.encode("utf-8")
        header.append(len(raw))
        header.extend(raw)
    # second header pass: bit width of each column
    tables = {}
    widths = []
    for name, values, table in columns:
        if table is None:
            low = min(values) if values else 0
            high = max(values) if values else 0
            span = high - low + 1
            tables[name] = ("raw", low)
            widths.append(_bit_width(span))
        else:
            tables[name] = ("dict", table)
            widths.append(_bit_width(len(table)))
    header.extend(widths)

    body = bytearray()
    for (name, values, table), width in zip(columns, widths):
        if table is None:
            _kind, low = tables[name]
            encoded = [value - low for value in values]
            body.extend(struct.pack(">q", low))
        else:
            _kind, lookup = tables[name]
            index_of = {value: position for position, value in enumerate(lookup)}
            encoded = [index_of[value] for value in values]
            body.extend(struct.pack(">I", len(lookup)))
            for value in lookup:
                if name == "extent":
                    body.extend(struct.pack(">HH", value[0], value[1]))
                else:
                    raw = value.encode("utf-8")
                    body.append(len(raw))
                    body.extend(raw)
        body.extend(_pack(encoded, width))
    body.append(0)  # reserved, keeps the body non-empty for tiny indexes
    header.extend(struct.pack(">I", len(records)))
    return bz2.compress(bytes(header) + bytes(body), 9)


def deserialize(data):
    """Rebuild an index from :func:`serialize` output."""
    raw = bz2.decompress(bytes(data))
    if raw[:4] != _MAGIC:
        raise ValueError("unknown index payload")
    pos = 4
    field_count = raw[pos]
    pos += 1
    names = []
    for _ in range(field_count):
        length = raw[pos]
        pos += 1
        names.append(raw[pos:pos + length].decode("utf-8"))
        pos += length
    widths = list(raw[pos:pos + field_count])
    pos += field_count

    # Every record carries every field, so the record count is stored once.
    count = struct.unpack(">I", raw[pos:pos + 4])[0]
    pos += 4

    decoded = {}
    for name, width in zip(names, widths):
        if name == "extent":
            table_len = struct.unpack(">I", raw[pos:pos + 4])[0]
            pos += 4
            table = []
            for _ in range(table_len):
                pair = struct.unpack(">HH", raw[pos:pos + 4])
                pos += 4
                table.append(pair)
            ids = _unpack(raw[pos:], width, count)
            pos += (count * width + 7) // 8
            decoded["w"] = [table[i][0] for i in ids]
            decoded["h"] = [table[i][1] for i in ids]
        elif name in ("name", "pass"):
            table_len = struct.unpack(">I", raw[pos:pos + 4])[0]
            pos += 4
            table = []
            for _ in range(table_len):
                length = raw[pos]
                pos += 1
                table.append(raw[pos:pos + length].decode("utf-8"))
                pos += length
            ids = _unpack(raw[pos:], width, count)
            pos += (count * width + 7) // 8
            decoded[name] = [table[i] for i in ids]
        else:
            low = struct.unpack(">q", raw[pos:pos + 8])[0]
            pos += 8
            values = _unpack(raw[pos:], width, count)
            pos += (count * width + 7) // 8
            decoded[name] = [value + low for value in values]

    records = []
    for position in range(count):
        records.append(
            {
                "id": position,
                "name": decoded["name"][position],
                "pass": decoded["pass"][position],
                "w": decoded["w"][position],
                "h": decoded["h"][position],
                "taps": decoded["taps"][position],
                "us": decoded["us"][position],
            }
        )
    postings = {tier["name"]: [] for tier in TIERS}
    for record in records:
        for tier in TIERS:
            if feeds(record, tier):
                postings[tier["name"]].append(record["id"])
    return _structure(records, postings)
