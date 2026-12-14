# SPDX-License-Identifier: LGPL-2.1-or-later
"""Alignment decisions without a CAD kernel: which drill holes get pegs and
how large pegs and relief holes are."""

from __future__ import annotations

import math

ALIGNMENT_MODES = ("None", "Pocket", "Rim")
JIG_PIN_STYLES = ("Pins", "Holes", "None")
MIN_PEG_DIAMETER = 0.3


def peg_diameter(hole_diameter, clearance):
    """Peg that fits a hole with `clearance` per side; None if too thin."""
    d = hole_diameter - 2.0 * clearance
    return d if d >= MIN_PEG_DIAMETER else None


def auto_pin_holes(holes, min_diameter=1.0):
    """Default pin holes: the two farthest-apart non-plated holes of at least
    min_diameter, else the two farthest-apart holes of any plating. Returns
    indices into `holes` (objects with x, y, diameter, plated)."""

    def farthest(indices):
        best = None
        for a in range(len(indices)):
            for b in range(a + 1, len(indices)):
                ha, hb = holes[indices[a]], holes[indices[b]]
                d = math.hypot(ha.x - hb.x, ha.y - hb.y)
                if best is None or d > best[0]:
                    best = (d, [indices[a], indices[b]])
        return best[1] if best else list(indices)

    big = [i for i, h in enumerate(holes) if h.diameter >= min_diameter]
    npth = [i for i in big if getattr(holes[i], "plated", None) is False]
    if len(npth) >= 2:
        return sorted(farthest(npth))
    if len(big) >= 2:
        return sorted(farthest(big))
    return big


def validate_pin_holes(indices, holes):
    """Keep indices that exist; return (valid, errors)."""
    valid = []
    errors = []
    for i in indices:
        if 0 <= i < len(holes):
            if i not in valid:
                valid.append(i)
        else:
            errors.append("pin hole index %d does not exist (0..%d)" % (i, len(holes) - 1))
    return valid, errors


def describe_hole(index, hole):
    kind = "PTH" if hole.plated else "NPTH" if hole.plated is False else "drill"
    return "#%d %s %.2f mm at (%.2f, %.2f)" % (index, kind, hole.diameter, hole.x, hole.y)
