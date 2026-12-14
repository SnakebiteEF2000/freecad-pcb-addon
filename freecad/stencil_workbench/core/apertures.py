# SPDX-License-Identifier: LGPL-2.1-or-later
"""Stencil layout decisions that need no CAD kernel: per-pad overrides,
windowpane grids, outer plate size, mounting-hole and label placement."""

from __future__ import annotations

import math
from dataclasses import dataclass

DISABLE_WORDS = ("off", "disable", "disabled", "skip", "none")


@dataclass
class Override:
    disabled: bool = False
    offset: float = None  # mm, replaces the global aperture offset


def parse_overrides(lines):
    """Parse 'KEY=VALUE' lines. KEY is a pad id ('U3#2', 'P17') or a component
    ('U3', applies to all its pads). VALUE is 'off' (or disable/skip) or an
    offset in mm ('-0.05', '0.1mm'). Returns (dict, errors)."""
    result = {}
    errors = []
    for raw in lines or []:
        line = raw.strip()
        if not line or line.startswith("#") and "=" not in line:
            continue
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip().lower()
        if not sep or not key or not value:
            errors.append("override %r: expected PAD=off or PAD=<offset mm>" % raw)
            continue
        if value in DISABLE_WORDS:
            result[key] = Override(disabled=True)
            continue
        try:
            result[key] = Override(offset=float(value[:-2] if value.endswith("mm") else value))
        except ValueError:
            errors.append("override %r: %r is neither 'off' nor a number" % (raw, value))
    return result, errors


def override_for(overrides, pad_id, component=None):
    """Exact pad id wins over a component-wide entry."""
    if pad_id in overrides:
        return overrides[pad_id]
    if component and component in overrides:
        return overrides[component]
    return None


def format_override(override):
    if override is None:
        return ""
    if override.disabled:
        return "off"
    return "%g" % override.offset


def merge_overrides(lines, edits):
    """Apply per-pad edits {pad_id: text} to override lines. Empty text
    removes the pad's own line; other lines (components, other pads, comments)
    are kept in order. Returns (new_lines, errors) and rejects invalid text."""
    errors = []
    replaced = {}
    for pad_id, text in edits.items():
        text = text.strip()
        if text:
            _, errs = parse_overrides(["%s=%s" % (pad_id, text)])
            if errs:
                errors.extend(errs)
                continue
        replaced[pad_id] = text
    out = []
    for line in lines or []:
        key = line.partition("=")[0].strip()
        if key in replaced:
            continue
        out.append(line)
    for pad_id, text in replaced.items():
        if text:
            out.append("%s=%s" % (pad_id, text))
    return out, errors


# ---------------------------------------------------------------- windowpane


def windowpane_grid(width, height, web, grid_x=0, grid_y=0, max_cell=2.0):
    """Cells per axis: explicit grid_x/grid_y (> 0) or automatic so that no
    cell edge exceeds max_cell."""

    def auto(size):
        if max_cell <= 0:
            return 1
        return max(1, int(math.ceil((size + web) / (max_cell + web) - 1e-9)))

    nx = grid_x if grid_x and grid_x > 0 else auto(width)
    ny = grid_y if grid_y and grid_y > 0 else auto(height)
    return nx, ny


def windowpane_webs(box, web, nx, ny):
    """Web strips (rectangles) that split box into nx x ny panes. The strips
    overhang the box slightly so a boolean cut leaves no slivers."""
    xmin, ymin, xmax, ymax = box
    w, h = xmax - xmin, ymax - ymin
    over = max(w, h) * 0.05 + web
    webs = []
    if nx > 1:
        cell = (w - (nx - 1) * web) / nx
        for i in range(1, nx):
            x0 = xmin + i * cell + (i - 1) * web
            webs.append((x0, ymin - over, x0 + web, ymax + over))
    if ny > 1:
        cell = (h - (ny - 1) * web) / ny
        for j in range(1, ny):
            y0 = ymin + j * cell + (j - 1) * web
            webs.append((xmin - over, y0, xmax + over, y0 + web))
    return webs


def windowpane_cells(box, web, nx, ny):
    """Pane rectangles (for estimates and tests)."""
    xmin, ymin, xmax, ymax = box
    cw = ((xmax - xmin) - (nx - 1) * web) / nx
    ch = ((ymax - ymin) - (ny - 1) * web) / ny
    cells = []
    for i in range(nx):
        for j in range(ny):
            x0 = xmin + i * (cw + web)
            y0 = ymin + j * (ch + web)
            cells.append((x0, y0, x0 + cw, y0 + ch))
    return cells


# ----------------------------------------------------------- plate layout


def outer_rect(board_box, mode="Border", border=10.0, size_x=100.0, size_y=100.0, min_margin=1.0):
    """Plate rectangle centred on the board. Returns (rect, warnings)."""
    xmin, ymin, xmax, ymax = board_box
    cx, cy = (xmin + xmax) / 2.0, (ymin + ymax) / 2.0
    bw, bh = xmax - xmin, ymax - ymin
    warnings = []
    if mode == "Fixed":
        w, h = size_x, size_y
        if w < bw + 2 * min_margin or h < bh + 2 * min_margin:
            w, h = max(w, bw + 2 * min_margin), max(h, bh + 2 * min_margin)
            warnings.append(
                "fixed outer size %.1f x %.1f is smaller than the board + %.1f mm margin; using %.1f x %.1f"
                % (size_x, size_y, min_margin, w, h)
            )
    else:
        b = max(border, 0.0)
        w, h = bw + 2 * b, bh + 2 * b
    return (cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0), warnings


def mounting_holes(outer, board_box, diameter, inset):
    """Hole centres at the four plate corners, `inset` from both edges.
    Holes that would touch the board area are dropped. Returns (points, warnings)."""
    xmin, ymin, xmax, ymax = outer
    pts = [(xmin + inset, ymin + inset), (xmax - inset, ymin + inset), (xmax - inset, ymax - inset), (xmin + inset, ymax - inset)]
    r = diameter / 2.0
    bx0, by0, bx1, by1 = board_box
    keep = []
    warnings = []
    for x, y in pts:
        inside_plate = xmin + r < x < xmax - r and ymin + r < y < ymax - r
        clear_of_board = x + r <= bx0 or x - r >= bx1 or y + r <= by0 or y - r >= by1
        if inside_plate and clear_of_board:
            keep.append((x, y))
    if len(keep) < len(pts):
        warnings.append(
            "%d of 4 mounting holes dropped (they would cut into the board area or the plate edge); "
            "increase the border or reduce the inset" % (len(pts) - len(keep))
        )
    return keep, warnings


def label_slot(outer, board_box, size, holes=(), hole_diameter=0.0, gap=0.5):
    """Where the label fits: centre of the band below the board (else above).
    Returns ((x_center, y_center, max_width), None) or (None, reason)."""
    xmin, ymin, xmax, ymax = outer
    bx0, by0, bx1, by1 = board_box
    for band_lo, band_hi in ((ymin, by0), (by1, ymax)):
        if band_hi - band_lo >= size + 2 * gap:
            yc = (band_lo + band_hi) / 2.0
            left, right = xmin + gap, xmax - gap
            for hx, hy in holes:
                if abs(hy - yc) < size / 2.0 + hole_diameter / 2.0 + gap:
                    if hx < (xmin + xmax) / 2.0:
                        left = max(left, hx + hole_diameter / 2.0 + gap)
                    else:
                        right = min(right, hx - hole_diameter / 2.0 - gap)
            return ((left + right) / 2.0, yc, right - left), None
    return None, "no border band is tall enough for a %.1f mm label" % size


def expand_label(text, **values):
    """Fill {project}, {side}, {thickness} placeholders; unknown ones stay."""

    class _Keep(dict):
        def __missing__(self, key):
            return "{" + key + "}"

    try:
        return text.format_map(_Keep(values))
    except (ValueError, IndexError):
        return text
