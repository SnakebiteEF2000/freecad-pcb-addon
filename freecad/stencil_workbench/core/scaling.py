# SPDX-License-Identifier: LGPL-2.1-or-later
"""Print auto-scaling and aperture checks (no FreeCAD).

A printed stencil is thicker than the metal stencil the paste layer was
designed for (KiCad paste margins assume ~0.12 mm). To deposit the same paste
volume, each aperture's area is scaled by t_ref / t:

* Area mode: scale the aperture about its centroid by sqrt(t_ref / t).
* UniformOffset mode: inset the outline by d so area(d) = area * t_ref / t.

Neither may make an aperture narrower than the printable minimum opening
(MinOpening = factor x nozzle) unless it already was; such apertures are
clamped and flagged. Every final aperture gets the IPC-7525 area ratio
area / (perimeter x thickness), which should be >= 0.66.

Printers make small openings smaller than modelled. XY compensation grows
every final aperture by a fixed offset per side after all of the above, so
the printed opening comes out at the designed size. The report's paste
volume, area ratio and width describe the designed opening (before
compensation); `model_mm2` is the area of the modelled, compensated opening.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

DEFAULT_LAYER_HEIGHT = 0.1
DEFAULT_LAYER_COUNT = 2
DEFAULT_REFERENCE_THICKNESS = 0.12
DEFAULT_NOZZLE = 0.4
DEFAULT_MIN_OPENING_FACTOR = 2.0
DEFAULT_XY_COMPENSATION = 0.05  # mm per side the printer closes an opening
IPC7525_MIN_AREA_RATIO = 0.66

REPORT_COLUMNS = (
    "pad",
    "component",
    "x",
    "y",
    "area_mm2",
    "final_mm2",
    "volume_pct",
    "area_ratio",
    "min_width",
    "scale",
    "override",
    "warnings",
    "model_mm2",
)


def printed_thickness(layer_height, layer_count):
    if layer_height <= 0 or layer_count < 1:
        raise ValueError("layer height must be > 0 and layer count >= 1")
    return layer_height * layer_count


def area_scale(reference_thickness, thickness):
    """Target area / original area for equal paste volume."""
    if thickness <= 0 or reference_thickness <= 0:
        raise ValueError("thicknesses must be > 0")
    return reference_thickness / thickness


def linear_scale(reference_thickness, thickness):
    return math.sqrt(area_scale(reference_thickness, thickness))


def min_opening(nozzle, factor=DEFAULT_MIN_OPENING_FACTOR):
    return nozzle * factor


def area_ratio(area, perimeter, thickness):
    """IPC-7525 area ratio: opening area / aperture wall area."""
    if perimeter <= 0 or thickness <= 0:
        return 0.0
    return area / (perimeter * thickness)


def clamp_linear_scale(scale, width, min_open):
    """Limit shrinking so the aperture width stays >= min(width, min_open).
    Returns (scale, clamped)."""
    if scale >= 1.0 or width <= 0:
        return scale, False
    floor = min(1.0, min_open / width)
    if scale < floor:
        return floor, True
    return scale, False


# Insets below this count as none, so a pad exactly at the min opening
# (width - min_open = +-1e-14 from float noise) always reports "not inset".
INSET_EPS = 1e-9


def max_inset(width, min_open):
    """Largest inset that keeps width - 2d >= min(width, min_open)."""
    d = (width - min_open) / 2.0
    return d if d > INSET_EPS else 0.0


def inset_guess(area, perimeter, target, corner=math.pi):
    """Inset d solving area - perimeter*d + corner*d^2 = target (rounded
    offset model; negative d grows)."""
    if perimeter <= 0:
        return 0.0
    if target <= area:
        # smaller root of corner d^2 - P d + (A - T) = 0
        disc = perimeter * perimeter - 4.0 * corner * (area - target)
        if disc < 0:
            return perimeter / (2.0 * corner)
        return (perimeter - math.sqrt(disc)) / (2.0 * corner)
    # grow: A + P g + corner g^2 = T, d = -g
    disc = perimeter * perimeter + 4.0 * corner * (target - area)
    return -(-perimeter + math.sqrt(disc)) / (2.0 * corner)


def solve_inset(area_fn, target, lo, hi, guess=None, rel_tol=1e-4, max_iter=30):
    """Find d in [lo, hi] with area_fn(d) == target for a decreasing area_fn.

    Safeguarded secant: secant steps from the current bracket, falling back
    to bisection. Returns (d, area, reached) where reached is False when the
    target lies outside [area_fn(hi), area_fn(lo)] (d is then the bound that
    comes closest). area_fn may return None for a vanished shape (treated as
    area 0).
    """

    def f(d):
        a = area_fn(d)
        return 0.0 if a is None else a

    a_lo, a_hi = f(lo), f(hi)
    if target >= a_lo:
        return lo, a_lo, abs(a_lo - target) <= rel_tol * max(target, 1e-12)
    if target <= a_hi:
        return hi, a_hi, abs(a_hi - target) <= rel_tol * max(target, 1e-12)
    d = guess if guess is not None and lo < guess < hi else (lo + hi) / 2.0
    a = f(d)
    for _ in range(max_iter):
        if abs(a - target) <= rel_tol * target:
            return d, a, True
        if a > target:
            lo, a_lo = d, a
        else:
            hi, a_hi = d, a
        # secant on the bracket, kept inside it
        if a_lo != a_hi:
            nd = lo + (a_lo - target) * (hi - lo) / (a_lo - a_hi)
        else:
            nd = (lo + hi) / 2.0
        if not (lo < nd < hi) or abs(nd - d) < 1e-12:
            nd = (lo + hi) / 2.0
        d = nd
        a = f(d)
    return d, a, abs(a - target) <= 10 * rel_tol * target


@dataclass
class ScalingSettings:
    printed: bool = True
    mode: str = "Area"  # 'Area' | 'UniformOffset' | 'None'
    thickness: float = DEFAULT_LAYER_HEIGHT * DEFAULT_LAYER_COUNT
    reference_thickness: float = DEFAULT_REFERENCE_THICKNESS
    nozzle: float = DEFAULT_NOZZLE
    min_opening_factor: float = DEFAULT_MIN_OPENING_FACTOR
    min_area_ratio: float = IPC7525_MIN_AREA_RATIO
    xy_compensation: float = 0.0  # mm per side, printed stencils only

    @property
    def compensation(self):
        """Offset per side applied to the final apertures (0 for metal)."""
        return self.xy_compensation if self.printed else 0.0

    @property
    def min_opening(self):
        return min_opening(self.nozzle, self.min_opening_factor) if self.printed else 0.0

    @property
    def scaling_active(self):
        return self.printed and self.mode in ("Area", "UniformOffset")

    @property
    def target_area_scale(self):
        return area_scale(self.reference_thickness, self.thickness) if self.scaling_active else 1.0


@dataclass
class ApertureMetrics:
    area: float
    perimeter: float
    min_width: float


def check_aperture(pieces, settings):
    """Warnings and the worst-case numbers for the final pieces of one pad.
    Returns (area_ratio, min_width, warnings)."""
    warnings = []
    if not pieces:
        return 0.0, 0.0, warnings
    ar = min(area_ratio(p.area, p.perimeter, settings.thickness) for p in pieces)
    width = min(p.min_width for p in pieces)
    if ar < settings.min_area_ratio:
        warnings.append("area ratio %.2f < %.2f (IPC-7525)" % (ar, settings.min_area_ratio))
    if settings.printed and width < settings.min_opening - 1e-9:
        warnings.append("opening %.2f mm < min %.2f mm (nozzle)" % (width, settings.min_opening))
    return ar, width, warnings


@dataclass
class ReportRow:
    pad: str
    component: str = ""
    x: float = 0.0
    y: float = 0.0
    area: float = 0.0
    final_area: float = 0.0
    volume_pct: float = 0.0
    area_ratio: float = 0.0
    min_width: float = 0.0
    scale: str = ""
    override: str = ""
    warnings: list = field(default_factory=list)
    model_area: float = None  # modelled (compensated) area; None = final_area

    def to_line(self):
        model = self.final_area if self.model_area is None else self.model_area
        return "\t".join(
            [
                self.pad,
                self.component,
                "%.3f" % self.x,
                "%.3f" % self.y,
                "%.4f" % self.area,
                "%.4f" % self.final_area,
                "%.0f" % self.volume_pct,
                "%.3f" % self.area_ratio,
                "%.3f" % self.min_width,
                self.scale,
                self.override,
                "; ".join(self.warnings),
                "%.4f" % model,
            ]
        )


def volume_pct(area, final_area, thickness, reference_thickness):
    """Paste volume of the final aperture relative to the original pad on the
    reference stencil, in percent."""
    if area <= 0 or reference_thickness <= 0:
        return 0.0
    return 100.0 * final_area * thickness / (area * reference_thickness)


def report_lines(rows):
    return ["\t".join(REPORT_COLUMNS)] + [r.to_line() for r in rows]


def parse_report_lines(lines):
    """Inverse of report_lines for the GUI table: list of dicts (strings)."""
    if not lines:
        return []
    header = lines[0].split("\t")
    out = []
    for line in lines[1:]:
        cells = line.split("\t")
        cells += [""] * (len(header) - len(cells))
        out.append(dict(zip(header, cells)))
    return out


def summarize(rows, settings):
    """Aggregate warnings for the object's Warnings property."""
    out = []
    low_ar = sum(1 for r in rows if any(w.startswith("area ratio") for w in r.warnings))
    narrow = sum(1 for r in rows if any(w.startswith("opening") for w in r.warnings))
    clamped = sum(1 for r in rows if any(w.startswith("clamped") for w in r.warnings))
    if low_ar:
        out.append("%d pad(s) below the IPC-7525 area ratio %.2f" % (low_ar, settings.min_area_ratio))
    if narrow:
        out.append("%d pad(s) narrower than the min opening %.2f mm" % (narrow, settings.min_opening))
    if clamped:
        out.append("%d pad(s) not scaled fully (min opening)" % clamped)
    return out
