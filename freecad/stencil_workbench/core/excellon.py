# SPDX-License-Identifier: LGPL-2.1-or-later
"""Pure-Python Excellon (NC drill) parser.

Supported: M48 header with METRIC/INCH (,LZ / ,TZ / ,000.000), M71/M72,
FMAT, tool table (TnC.. with optional F/S/B/H/Z words), decimal and
implied-decimal coordinates, G90/G91, drill hits, G85 slots, routed slots
(G00 move, M15 plunge, G01 cut, M16/M17 retract), KiCad X2-style comments
(`; #@! TF.FileFunction,Plated|NonPlated` per file and
`; #@! TA.AperFunction,Plated|NonPlated` per tool) for PTH/NPTH.
All results are in millimetres.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace

from . import geometry as g

INCH = 25.4


class ExcellonError(ValueError):
    pass


@dataclass
class Tool:
    number: int
    diameter: float
    plated: bool = None


@dataclass
class Hole:
    x: float
    y: float
    diameter: float
    plated: bool
    tool: int


@dataclass
class Slot:
    start: tuple
    end: tuple
    diameter: float
    plated: bool
    tool: int


@dataclass
class DrillFile:
    holes: list = field(default_factory=list)
    slots: list = field(default_factory=list)
    tools: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)
    plated: bool = None  # file-level plating, if known
    units: str = "MM"

    def counts_by_diameter(self):
        out = {}
        for h in self.holes:
            key = round(h.diameter, 4)
            out[key] = out.get(key, 0) + 1
        return out

    def bbox(self):
        """(xmin, ymin, xmax, ymax) of all holes and slots incl. their
        diameter, or None for an empty file."""
        circles = [(h.x, h.y, h.diameter) for h in self.holes]
        circles += [(p[0], p[1], s.diameter) for s in self.slots for p in (s.start, s.end)]
        box = None
        for x, y, d in circles:
            r = d / 2.0
            box = g.bbox_union(box, (x - r, y - r, x + r, y + r))
        return box

    def translated(self, dx, dy):
        """Copy with every hole and slot moved by (dx, dy); order kept."""
        return replace(
            self,
            holes=[replace(h, x=h.x + dx, y=h.y + dy) for h in self.holes],
            slots=[
                replace(s, start=(s.start[0] + dx, s.start[1] + dy), end=(s.end[0] + dx, s.end[1] + dy))
                for s in self.slots
            ],
            warnings=list(self.warnings),
        )


_COORD_RE = re.compile(r"([XY])([+-]?[\d.]+)")


class _Parser:
    def __init__(self, plated):
        self.f = DrillFile(plated=plated)
        self.units = "MM"
        self.zeros = None  # 'LZ' (leading kept) or 'TZ' (trailing kept)
        self.int_digits = None
        self.dec_digits = None
        self.incremental = False
        self.tool = None
        self.x = 0.0
        self.y = 0.0
        self.route = False  # G00/G01 route mode
        self.plunged = False
        self.pending_tool_plated = None
        self.in_header = False
        self.done = False

    def warn(self, msg):
        if msg not in self.f.warnings:
            self.f.warnings.append(msg)

    # -- numbers
    def scale(self):
        return INCH if self.units == "IN" else 1.0

    def number(self, s):
        if "." in s:
            return float(s) * self.scale()
        sign = -1.0 if s.startswith("-") else 1.0
        digits = s.lstrip("+-")
        if self.units == "IN":
            idig, ddig = self.int_digits or 2, self.dec_digits or 4
        else:
            idig, ddig = self.int_digits or 3, self.dec_digits or 3
        if self.zeros == "LZ":
            # leading zeros present, trailing zeros may be dropped
            digits = digits.ljust(idig + ddig, "0")
        v = int(digits or "0") / (10.0**ddig)
        return sign * v * self.scale()

    def point(self, text):
        coords = dict(_COORD_RE.findall(text))
        x = self.number(coords["X"]) if "X" in coords else None
        y = self.number(coords["Y"]) if "Y" in coords else None
        if self.incremental:
            return (self.x + (x or 0.0), self.y + (y or 0.0))
        return (self.x if x is None else x, self.y if y is None else y)

    # -- header
    def comment(self, line):
        body = line.lstrip(";").strip()
        if body.startswith("#@!"):
            attr = body[3:].strip()
            if attr.startswith("TF.FileFunction,"):
                kind = attr.split(",")[1]
                if kind == "Plated":
                    self.f.plated = True
                elif kind == "NonPlated":
                    self.f.plated = False
            elif attr.startswith("TA.AperFunction,"):
                kind = attr.split(",")[1]
                self.pending_tool_plated = {"Plated": True, "NonPlated": False}.get(kind)
            return
        m = re.match(r"FILE_FORMAT\s*=\s*(\d+):(\d+)", body)
        if m:
            self.int_digits, self.dec_digits = int(m.group(1)), int(m.group(2))

    def units_line(self, line):
        parts = line.split(",")
        self.units = "IN" if parts[0] == "INCH" else "MM"
        for p in parts[1:]:
            if p in ("LZ", "TZ"):
                self.zeros = p
            elif re.match(r"^0+\.0+$", p):
                a, b = p.split(".")
                self.int_digits, self.dec_digits = len(a), len(b)

    def tool_def(self, line):
        m = re.match(r"^T(\d+)(.*)$", line)
        num = int(m.group(1))
        c = re.search(r"C([\d.]+)", m.group(2))
        if not c:
            return False
        dia = self.number(c.group(1)) if "." not in c.group(1) else float(c.group(1)) * self.scale()
        plated = self.pending_tool_plated
        self.pending_tool_plated = None
        self.f.tools[num] = Tool(num, dia, plated)
        return True

    # -- body
    def select_tool(self, num):
        if num == 0:
            self.tool = None
            return
        if num not in self.f.tools:
            raise ExcellonError("tool T%d used but not defined" % num)
        self.tool = self.f.tools[num]

    def plated_of(self, tool):
        return tool.plated if tool.plated is not None else self.f.plated

    def add_hole(self, p):
        if self.tool is None:
            raise ExcellonError("drill hit without a selected tool")
        self.f.holes.append(Hole(p[0], p[1], self.tool.diameter, self.plated_of(self.tool), self.tool.number))

    def add_slot(self, a, b):
        if self.tool is None:
            raise ExcellonError("slot without a selected tool")
        self.f.slots.append(Slot(a, b, self.tool.diameter, self.plated_of(self.tool), self.tool.number))

    def line(self, line):
        if not line:
            return
        if line.startswith(";"):
            self.comment(line)
            return
        if line == "M48":
            self.in_header = True
            return
        if self.in_header:
            if line in ("%", "M95"):
                self.in_header = False
                return
            if line.startswith("METRIC") or line.startswith("INCH"):
                self.units_line(line)
                return
            if line.startswith("T") and self.tool_def(line):
                return
            if line in ("M71", "M72"):
                self.units = "MM" if line == "M71" else "IN"
                return
            if line.startswith("FMAT") or line.startswith("VER") or line in ("ICI,OFF", "G90", "ATC,ON", "ATC,OFF"):
                return
            if line == "ICI,ON" or line == "ICI":
                self.incremental = True
                return
            self.warn("unknown header line %r ignored" % line)
            return
        if line == "%":
            return
        if line in ("M30", "M00"):
            self.done = True
            return
        if line in ("M71", "M72"):
            self.units = "MM" if line == "M71" else "IN"
            return
        if line.startswith("METRIC") or line.startswith("INCH"):
            self.units_line(line)
            return
        m = re.match(r"^T(\d+)(.*)$", line)
        if m:
            if "C" in m.group(2):
                self.tool_def(line)  # tool defined in the body (allowed by some writers)
            self.select_tool(int(m.group(1)))
            return
        if line == "G90":
            self.incremental = False
            return
        if line == "G91":
            self.incremental = True
            return
        if line == "G05" or line == "G81":
            self.route = False
            self.plunged = False
            return
        if line == "M15":
            self.plunged = True
            return
        if line in ("M16", "M17"):
            self.plunged = False
            return
        if line.startswith("G00"):
            self.route = True
            self.x, self.y = self.point(line[3:])
            return
        if line.startswith("G01"):
            self.route = True
            p = self.point(line[3:])
            if self.plunged:
                self.add_slot((self.x, self.y), p)
            self.x, self.y = p
            return
        if line.startswith("G02") or line.startswith("G03"):
            self.warn("routed arcs (G02/G03) approximated by straight slots")
            p = self.point(re.sub(r"A[\d.]+", "", line[3:]))
            if self.plunged:
                self.add_slot((self.x, self.y), p)
            self.x, self.y = p
            return
        if "G85" in line:
            a_txt, b_txt = line.split("G85", 1)
            a = self.point(a_txt)
            self.x, self.y = a
            b = self.point(b_txt)
            self.add_slot(a, b)
            self.x, self.y = b
            return
        if line[0] in "XY":
            p = self.point(line)
            if self.route:
                if self.plunged:
                    self.add_slot((self.x, self.y), p)
            else:
                self.add_hole(p)
            self.x, self.y = p
            return
        if line.startswith("G") or line.startswith("M"):
            self.warn("unknown command %r ignored" % line)
            return
        self.warn("unknown line %r ignored" % line)


def parse_excellon(text, plated=None):
    """Parse Excellon text. `plated` is the default for tools without their own
    plating attribute (e.g. from a -PTH / -NPTH filename); a TF.FileFunction
    comment in the file overrides it."""
    p = _Parser(plated)
    for raw in text.splitlines():
        if p.done:
            break
        p.line(raw.strip())
    p.f.units = p.units
    if not p.done:
        p.warn("missing M30 end-of-program")
    return p.f


def parse_excellon_file(path, plated=None):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return parse_excellon(fh.read(), plated)


def merged_holes(drill_files):
    """Holes of several drill files in order, as one indexable list."""
    out = []
    for f in drill_files:
        out.extend(f.holes)
    return out
