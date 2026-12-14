# SPDX-License-Identifier: LGPL-2.1-or-later
"""XY calibration plate for printed stencils (no FreeCAD).

A plate as thick as the stencil (same layer height and layer count) with
one column per nominal width: a slot, a square hole and a round hole, and
the width engraved above the column. Print it with the stencil's slicer
settings, measure the openings and enter the results; the per-side XY
compensation is the mean of (nominal - measured) / 2, plus whatever
compensation the plate itself was modelled with.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

DEFAULT_MIN_WIDTH = 0.3
DEFAULT_MAX_WIDTH = 1.2
DEFAULT_WIDTH_STEP = 0.1
DEFAULT_SLOT_LENGTH = 5.0
DEFAULT_LABEL_SIZE = 3.5
KINDS = ("slot", "square", "round")  # rows from top to bottom
CHAR_WIDTH = 0.65  # digit advance / text height, for spacing estimates (DejaVu Sans ~0.64)


def nominal_widths(lo=DEFAULT_MIN_WIDTH, hi=DEFAULT_MAX_WIDTH, step=DEFAULT_WIDTH_STEP):
    """lo, lo + step, ... up to hi (inclusive, within rounding)."""
    if lo <= 0 or step <= 0 or hi < lo:
        raise ValueError("widths need 0 < min <= max and step > 0")
    n = int(math.floor((hi - lo) / step + 1e-6)) + 1
    return [round(lo + i * step, 4) for i in range(n)]


def label_unit(widths):
    """0.1 mm if every width is a multiple of it, else 0.01 mm."""
    tenths = all(abs(w * 10 - round(w * 10)) < 1e-6 for w in widths)
    return 0.1 if tenths else 0.01


def width_label(width, unit):
    """Width in label units: 0.3 mm -> '3' (unit 0.1), 0.35 -> '35' (0.01)."""
    return "%d" % round(width / unit)


@dataclass
class Feature:
    kind: str  # 'slot' | 'square' | 'round'
    nominal: float  # designed opening width (mm)
    x: float  # centre
    y: float
    w: float  # extent in x (diameter for round)
    h: float  # extent in y


@dataclass
class Text:
    text: str
    x: float  # centre
    y: float
    size: float
    max_width: float


@dataclass
class CalibrationLayout:
    plate: tuple  # (xmin, ymin, xmax, ymax), lower-left at the origin
    features: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    unit: float = 0.1


def layout(widths, slot_length=DEFAULT_SLOT_LENGTH, label_size=DEFAULT_LABEL_SIZE, gap=1.5, margin=3.0,
           title=""):
    """Plate, features and engraved texts. Columns run left to right in the
    order of `widths`; rows from the top: width labels, slots (vertical, the
    width is measured across x), squares, round holes, then the title."""
    if not widths:
        raise ValueError("no widths for the calibration plate")
    unit = label_unit(widths)
    labels = [width_label(w, unit) for w in widths]
    max_w = max(widths)
    pitch = max(max_w + gap, CHAR_WIDTH * label_size * max(len(t) for t in labels) + gap)
    width = 2 * margin + pitch * len(widths)
    rows = [  # (name, height), bottom to top
        ("title", label_size),
        ("round", max_w),
        ("square", max_w),
        ("slot", max(slot_length, max_w)),
        ("labels", label_size),
    ]
    height = 2 * margin + sum(h for _, h in rows) + gap * (len(rows) - 1)
    centre = {}
    y = margin
    for name, h in rows:
        centre[name] = y + h / 2.0
        y += h + gap
    out = CalibrationLayout((0.0, 0.0, width, height), unit=unit)
    for i, (w, text) in enumerate(zip(widths, labels, strict=True)):
        x = margin + (i + 0.5) * pitch
        out.features.append(Feature("slot", w, x, centre["slot"], w, max(slot_length, w)))
        out.features.append(Feature("square", w, x, centre["square"], w, w))
        out.features.append(Feature("round", w, x, centre["round"], w, w))
        out.texts.append(Text(text, x, centre["labels"], label_size, pitch - 0.5))
    if title:
        out.texts.append(Text(title, width / 2.0, centre["title"], label_size, width - 2 * margin))
    return out


def parse_measurements(lines):
    """Lines 'nominal=measured' in mm, optionally with a leading word
    ('slot 0.6=0.47'). Empty lines and lines starting with '#' are skipped.
    Returns ([(nominal, measured)], errors)."""
    pairs = []
    errors = []
    for raw in lines or []:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        left, sep, right = line.partition("=")
        try:
            if not sep:
                raise ValueError
            nominal = float(left.split()[-1])
            measured = float(right.strip().lower().removesuffix("mm"))
        except (ValueError, IndexError):
            errors.append("measurement %r: expected nominal=measured in mm, e.g. 0.6=0.47" % raw)
            continue
        if nominal <= 0 or measured <= 0:
            errors.append("measurement %r: closed or invalid openings tell nothing, leave them out" % raw)
            continue
        pairs.append((nominal, measured))
    return pairs, errors


def suggest_compensation(pairs, applied=0.0):
    """Per-side XY compensation from measured openings: the mean of
    (nominal + 2 x applied - measured) / 2, i.e. how much the printer closes
    each side. `applied` is the compensation the measured plate was modelled
    with. None without measurements."""
    if not pairs:
        return None
    return sum((n + 2.0 * applied - m) / 2.0 for n, m in pairs) / len(pairs)
