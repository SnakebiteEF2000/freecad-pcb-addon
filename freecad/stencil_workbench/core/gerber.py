# SPDX-License-Identifier: LGPL-2.1-or-later
"""Pure-Python RS-274X (Gerber X2/X3 compatible) parser.

Supported: FS/MO, AD (C, R, O, P and macros), AM macros with arithmetic
expressions, variables and primitives 1, 2/20, 21, 22, 4, 5, 7; D01/D02/D03,
G01/G02/G03 with G74/G75, G36/G37 regions, LPD/LPC, SR step-and-repeat,
LM/LR/LS on flashes, deprecated G70/G71/G90/G91/G54 and modal coordinates.
Attributes (TF/TA/TO/TD) do not change geometry; TF.FileFunction is kept for
layer detection and TO.C (component reference) labels pads.

Output is a GerberLayer with ordered Features. Feature.shapes() gives the
aperture image as ordered (exposure, ring) pairs in absolute millimetres; the
feature's own polarity (dark / clear) says how the image is applied to the
layer.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace

from . import geometry as g

INCH = 25.4


class GerberError(ValueError):
    pass


# ------------------------------------------------------------ expressions

_TOKEN_RE = re.compile(r"\s*(?:(\d+\.?\d*|\.\d+)|(\$\d+)|([-+xX/()]))")


def eval_expr(text, variables):
    """Evaluate an aperture-macro arithmetic expression.

    Grammar: + - (binary and unary), x/X (multiply), /, parentheses, decimal
    numbers and $n variables (undefined variables are 0).
    """
    tokens = []
    pos = 0
    text = text.strip()
    while pos < len(text):
        m = _TOKEN_RE.match(text, pos)
        if not m or m.end() == pos:
            raise GerberError("bad macro expression %r" % text)
        pos = m.end()
        if m.group(1) is not None:
            tokens.append(("num", float(m.group(1))))
        elif m.group(2) is not None:
            tokens.append(("num", float(variables.get(int(m.group(2)[1:]), 0.0))))
        else:
            op = m.group(3)
            tokens.append(("op", "x" if op == "X" else op))
    idx = [0]

    def peek():
        return tokens[idx[0]] if idx[0] < len(tokens) else (None, None)

    def take():
        tok = peek()
        idx[0] += 1
        return tok

    def expr():
        v = term()
        while peek() in (("op", "+"), ("op", "-")):
            op = take()[1]
            r = term()
            v = v + r if op == "+" else v - r
        return v

    def term():
        v = factor()
        while peek() in (("op", "x"), ("op", "/")):
            op = take()[1]
            r = factor()
            if op == "x":
                v *= r
            else:
                if r == 0:
                    raise GerberError("division by zero in %r" % text)
                v /= r
        return v

    def factor():
        kind, val = take()
        if kind == "op" and val == "-":
            return -factor()
        if kind == "op" and val == "+":
            return factor()
        if kind == "op" and val == "(":
            v = expr()
            if take() != ("op", ")"):
                raise GerberError("missing ) in %r" % text)
            return v
        if kind == "num":
            return val
        raise GerberError("unexpected token in %r" % text)

    if not tokens:
        raise GerberError("empty macro expression")
    result = expr()
    if idx[0] != len(tokens):
        raise GerberError("trailing tokens in %r" % text)
    return result


# ------------------------------------------------------------ apertures


@dataclass
class Macro:
    name: str
    statements: list  # raw statement strings (comments removed)

    def evaluate(self, params, tol=g.DEFAULT_TOL, warnings=None):
        """Return the macro image as [(exposure, ring)] at the origin."""
        variables = {i + 1: v for i, v in enumerate(params)}
        shapes = []
        for st in self.statements:
            if st.startswith("$"):
                name, _, expr = st.partition("=")
                variables[int(name[1:])] = eval_expr(expr, variables)
                continue
            parts = [p.strip() for p in st.split(",")]
            code = int(parts[0])
            mods = [eval_expr(p, variables) for p in parts[1:] if p != ""]
            shapes.extend(_macro_primitive(code, mods, tol, warnings, self.name))
        return shapes


def _exposure(v):
    # 1 = on, 0 = off, 2 = toggle (deprecated, treated as on)
    return int(round(v)) != 0


def _mod(mods, i, default=0.0):
    return mods[i] if i < len(mods) else default


def _macro_primitive(code, m, tol, warnings, name):
    if code == 1:  # circle: exp, diameter, cx, cy, [rot]
        ring = g.circle_ring(_mod(m, 2), _mod(m, 3), _mod(m, 1) / 2.0, tol)
        return [(_exposure(m[0]), g.rotate_ring(ring, _mod(m, 4)))]
    if code in (2, 20):  # vector line: exp, width, sx, sy, ex, ey, rot
        w = _mod(m, 1)
        s = (_mod(m, 2), _mod(m, 3))
        e = (_mod(m, 4), _mod(m, 5))
        length = math.dist(s, e)
        if length < g.EPS or w <= 0:
            return []
        ux, uy = (e[0] - s[0]) / length, (e[1] - s[1]) / length
        nx, ny = -uy * w / 2.0, ux * w / 2.0
        ring = [(s[0] + nx, s[1] + ny), (s[0] - nx, s[1] - ny), (e[0] - nx, e[1] - ny), (e[0] + nx, e[1] + ny)]
        return [(_exposure(m[0]), g.rotate_ring(ring, _mod(m, 6)))]
    if code == 21:  # center line: exp, width, height, cx, cy, rot
        w, h, cx, cy = _mod(m, 1), _mod(m, 2), _mod(m, 3), _mod(m, 4)
        ring = [(cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2), (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2)]
        return [(_exposure(m[0]), g.rotate_ring(ring, _mod(m, 5)))]
    if code == 22:  # lower-left line (deprecated): exp, width, height, x, y, rot
        w, h, x, y = _mod(m, 1), _mod(m, 2), _mod(m, 3), _mod(m, 4)
        ring = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        return [(_exposure(m[0]), g.rotate_ring(ring, _mod(m, 5)))]
    if code == 4:  # outline: exp, n, x0, y0, ..., xn, yn, rot
        n = int(round(_mod(m, 1)))
        coords = m[2 : 2 + 2 * (n + 1)]
        ring = [(coords[i], coords[i + 1]) for i in range(0, len(coords) - 1, 2)]
        rot = _mod(m, 2 + 2 * (n + 1))
        ring = g.clean_ring(ring)
        return [(_exposure(m[0]), g.rotate_ring(ring, rot))]
    if code == 5:  # polygon: exp, vertices, cx, cy, diameter, rot
        ring = g.regular_polygon(_mod(m, 2), _mod(m, 3), _mod(m, 4), int(round(_mod(m, 1))))
        return [(_exposure(m[0]), g.rotate_ring(ring, _mod(m, 5)))]
    if code == 7:  # thermal: cx, cy, outer d, inner d, gap, rot
        return [(True, ring) for ring in _thermal(m, tol)]
    if warnings is not None:
        warnings.append("macro %s: primitive %d not supported, skipped" % (name, code))
    return []


def _thermal(m, tol):
    cx, cy = _mod(m, 0), _mod(m, 1)
    ro, ri, gap, rot = _mod(m, 2) / 2.0, _mod(m, 3) / 2.0, _mod(m, 4) / 2.0, _mod(m, 5)
    if gap >= ro:
        return []
    rings = []
    a_out0 = math.asin(gap / ro)
    n = max(2, g.segments_for_sweep(ro, math.pi / 2, tol))
    for q in range(4):
        pts = []
        for i in range(n + 1):
            a = a_out0 + (math.pi / 2 - 2 * a_out0) * i / n
            pts.append((ro * math.cos(a), ro * math.sin(a)))
        if gap < ri:
            a_in0 = math.asin(gap / ri)
            for i in range(n + 1):
                a = (math.pi / 2 - a_in0) - (math.pi / 2 - 2 * a_in0) * i / n
                pts.append((ri * math.cos(a), ri * math.sin(a)))
        else:
            pts.append((gap, gap))
        ring = g.rotate_ring(pts, 90.0 * q)
        ring = g.translate_ring(ring, cx, cy)
        rings.append(g.clean_ring(g.rotate_ring(ring, rot)))
    return rings


@dataclass
class Aperture:
    code: int
    template: str  # 'C', 'R', 'O', 'P' or a macro name
    params: list
    macro: Macro = None
    _cache: dict = field(default_factory=dict, repr=False)

    @property
    def is_circle(self):
        return self.template == "C"

    @property
    def radius(self):
        """Stroke radius for draws (circle apertures; else half the smaller size)."""
        if self.template == "C":
            return self.params[0] / 2.0
        if self.template in ("R", "O") and len(self.params) >= 2:
            return min(self.params[0], self.params[1]) / 2.0
        if self.template == "P":
            return self.params[0] / 2.0
        return 0.0

    def image(self, tol=g.DEFAULT_TOL, warnings=None):
        """Aperture image at the origin as [(exposure, ring)]."""
        key = round(tol, 9)
        if key not in self._cache:
            self._cache[key] = self._build(tol, warnings)
        return self._cache[key]

    def _hole(self, idx, tol):
        if len(self.params) > idx and self.params[idx] > 0:
            return [(False, g.circle_ring(0.0, 0.0, self.params[idx] / 2.0, tol))]
        return []

    def _build(self, tol, warnings):
        p = self.params
        t = self.template
        if t == "C":
            return [(True, g.circle_ring(0.0, 0.0, p[0] / 2.0, tol))] + self._hole(1, tol)
        if t == "R":
            w, h = p[0], p[1]
            ring = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
            return [(True, ring)] + self._hole(2, tol)
        if t == "O":
            w, h = p[0], p[1]
            if abs(w - h) < g.EPS:
                ring = g.circle_ring(0.0, 0.0, w / 2.0, tol)
            elif w > h:
                ring = g.stroke_line((-(w - h) / 2, 0.0), ((w - h) / 2, 0.0), h / 2.0, tol)
            else:
                ring = g.stroke_line((0.0, -(h - w) / 2), (0.0, (h - w) / 2), w / 2.0, tol)
            return [(True, ring)] + self._hole(2, tol)
        if t == "P":
            rot = p[2] if len(p) > 2 else 0.0
            ring = g.regular_polygon(0.0, 0.0, p[0], int(round(p[1])), rot)
            return [(True, ring)] + self._hole(3, tol)
        if self.macro is None:
            raise GerberError("aperture D%d uses undefined macro %s" % (self.code, t))
        shapes = []
        for exp, ring in self.macro.evaluate(p, tol, warnings):
            ring = g.clean_ring(ring)
            if len(ring) >= 3:
                shapes.append((exp, ring))
        return shapes


# ------------------------------------------------------------- features


@dataclass
class Feature:
    """One graphical object, in file order.

    kind: 'flash' | 'line' | 'arc' | 'region'
    dark: polarity (LPD True, LPC False)
    aperture: Aperture (None for regions)
    position: flash point (None otherwise)
    segments: centre-line path (draws) or region contours (list of lists)
    component: reference from %TO.C% at the time, if any
    transform: (mirror 'N'|'X'|'Y'|'XY', rotation deg, scale) for flashes
    """

    kind: str
    dark: bool
    aperture: Aperture = None
    position: tuple = None
    segments: list = field(default_factory=list)
    component: str = None
    transform: tuple = ("N", 0.0, 1.0)

    def shapes(self, tol=g.DEFAULT_TOL):
        if self.kind == "flash":
            out = []
            mirror, rot, scale = self.transform
            for exp, ring in self.aperture.image(tol):
                r = ring
                if mirror in ("X", "XY"):
                    r = [(-x, y) for x, y in reversed(r)]
                if mirror in ("Y", "XY"):
                    r = [(x, -y) for x, y in reversed(r)]
                if rot:
                    r = g.rotate_ring(r, rot)
                if scale != 1.0:
                    r = g.scale_ring(r, scale, (0.0, 0.0))
                out.append((exp, g.translate_ring(r, self.position[0], self.position[1])))
            return out
        if self.kind == "region":
            out = []
            for contour in self.segments:
                ring = g.path_ring(contour, tol)
                if g.is_valid_ring(ring):
                    out.append((True, ring))
            return out
        seg = self.segments[0]
        ap = self.aperture
        if self.kind == "line":
            if ap.template == "R":
                return [(True, g.stroke_line_rect(seg.start, seg.end, ap.params[0], ap.params[1]))]
            return [(True, g.stroke_line(seg.start, seg.end, ap.radius, tol))]
        # arc
        sweep = g.arc_sweep(seg.start, seg.end, seg.center, seg.clockwise)
        if abs(abs(sweep) - 2 * math.pi) < 1e-6:
            r = math.dist(seg.start, seg.center)
            out = [(True, g.circle_ring(seg.center[0], seg.center[1], r + ap.radius, tol))]
            if r - ap.radius > g.EPS:
                out.append((False, g.circle_ring(seg.center[0], seg.center[1], r - ap.radius, tol)))
            return out
        return [(True, g.stroke_arc(seg.start, seg.end, seg.center, seg.clockwise, ap.radius, tol))]

    def bbox(self, tol=g.DEFAULT_TOL):
        box = None
        for exp, ring in self.shapes(tol):
            if exp:
                box = g.bbox_union(box, g.bbox(ring))
        return box

    def translated(self, dx, dy):
        pos = None if self.position is None else (self.position[0] + dx, self.position[1] + dy)
        if self.kind == "region":
            segs = [[s.translated(dx, dy) for s in c] for c in self.segments]
        else:
            segs = [s.translated(dx, dy) for s in self.segments]
        return replace(self, position=pos, segments=segs)


@dataclass
class Pad:
    """A dark paste feature, addressable for per-pad overrides."""

    id: str
    index: int  # 1-based position among the layer's pads
    feature: Feature
    clears: list = field(default_factory=list)  # later clear features overlapping this pad

    @property
    def component(self):
        return self.feature.component

    @property
    def aperture(self):
        ap = self.feature.aperture
        return None if ap is None else "D%d" % ap.code

    @property
    def position(self):
        if self.feature.position is not None:
            return self.feature.position
        box = self.feature.bbox()
        return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


@dataclass
class GerberLayer:
    features: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    file_function: str = None  # %TF.FileFunction% value, e.g. "Paste,Top"
    file_polarity: str = None
    apertures: dict = field(default_factory=dict)

    def flashes(self):
        return [f for f in self.features if f.kind == "flash"]

    def bbox(self, tol=g.DEFAULT_TOL):
        box = None
        for f in self.features:
            if f.dark:
                box = g.bbox_union(box, f.bbox(tol))
        return box

    def polygons(self, tol=g.DEFAULT_TOL):
        """[(dark, [(exposure, ring), ...])] per feature, in file order."""
        return [(f.dark, f.shapes(tol)) for f in self.features]

    def translated(self, dx, dy):
        """Copy with every feature moved by (dx, dy); order (and so pad ids) kept."""
        return replace(self, features=[f.translated(dx, dy) for f in self.features], warnings=list(self.warnings))

    def pads(self, tol=g.DEFAULT_TOL):
        """Dark features as Pads with stable ids.

        Id: '<component>#<k>' (k-th paste feature of that component in file
        order) when %TO.C% is present, otherwise 'P<index>'.
        """
        pads = []
        per_comp = {}
        boxes = []
        for f in self.features:
            if f.dark:
                n = len(pads) + 1
                if f.component:
                    k = per_comp.get(f.component, 0) + 1
                    per_comp[f.component] = k
                    pid = "%s#%d" % (f.component, k)
                else:
                    pid = "P%d" % n
                pads.append(Pad(pid, n, f))
                boxes.append(f.bbox(tol))
            else:
                cbox = f.bbox(tol)
                if cbox is None:
                    continue
                for pad, box in zip(pads, boxes):
                    if box is not None and g.bbox_overlap(box, cbox):
                        pad.clears.append(f)
        return pads


# ----------------------------------------------------------- tokenizer


def tokenize(text):
    """Yield ('ext', block) for %...% blocks and ('word', cmd) for *-commands."""
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in " \r\n\t":
            i += 1
            continue
        if c == "%":
            j = text.find("%", i + 1)
            if j < 0:
                raise GerberError("unterminated extended command at offset %d" % i)
            block = text[i + 1 : j].replace("\r", "").replace("\n", "")
            yield ("ext", block)
            i = j + 1
            continue
        j = text.find("*", i)
        if j < 0:
            rest = text[i:].strip()
            if rest:
                raise GerberError("unterminated command %r" % rest[:40])
            break
        yield ("word", text[i:j].replace("\r", "").replace("\n", "").strip())
        i = j + 1


# -------------------------------------------------------------- parser

_COORD_RE = re.compile(r"([XYIJ])([+-]?[\d.]+)")
_AD_RE = re.compile(r"^ADD(\d+)([A-Za-z_.$][^,]*)(?:,(.*))?$")


class _Parser:
    def __init__(self, tol):
        self.tol = tol
        self.layer = GerberLayer()
        self.units = None
        self.fmt = None  # (zero_omission 'L'|'T', notation 'A'|'I', xi, xd, yi, yd)
        self.macros = {}
        self.apertures = {}
        self.current_ap = None
        self.x = 0.0
        self.y = 0.0
        self.interp = 1  # 1 linear, 2 cw, 3 ccw
        self.quadrant = "multi"
        self.last_op = None
        self.dark = True
        self.region = False
        self.contour = []
        self.contours = []
        self.component = None
        self.sr = None  # (start index, nx, ny, dx, dy)
        self.transform = ["N", 0.0, 1.0]
        self.done = False

    # -- helpers
    def warn(self, msg):
        if msg not in self.layer.warnings:
            self.layer.warnings.append(msg)

    def scale(self):
        if self.units is None:
            self.warn("no MO units command, assuming millimetres")
            self.units = "MM"
        return INCH if self.units == "IN" else 1.0

    def coord(self, axis, s):
        if self.fmt is None:
            self.warn("coordinates before FS, assuming %FSLAX36Y36%")
            self.fmt = ("L", "A", 3, 6, 3, 6)
        zero, _, xi, xd, yi, yd = self.fmt
        dec = yd if axis in "YJ" else xd
        total = (yi + yd) if axis in "YJ" else (xi + xd)
        if "." in s:
            v = float(s)
        else:
            sign = -1.0 if s.startswith("-") else 1.0
            digits = s.lstrip("+-")
            if zero == "T":
                digits = digits.ljust(total, "0")
            v = sign * int(digits or "0") / (10.0**dec)
        return v * self.scale()

    # -- extended commands
    def extended(self, block):
        if block.startswith("AM"):
            self.define_macro(block)
            return
        for cmd in [c.strip() for c in block.split("*") if c.strip()]:
            self.ext_command(cmd)

    def define_macro(self, block):
        parts = [p.strip() for p in block[2:].split("*")]
        name = parts[0]
        statements = []
        for st in parts[1:]:
            if not st:
                continue
            if st == "0" or st.startswith("0 ") or st.startswith("0,"):
                continue  # comment primitive
            statements.append(st.replace(" ", ""))
        self.macros[name] = Macro(name, statements)

    def ext_command(self, cmd):
        code = cmd[:2]
        if code == "FS":
            m = re.match(r"^FS([LTD]?)([AI])X(\d)(\d)Y(\d)(\d)$", cmd)
            if not m:
                raise GerberError("bad FS command %r" % cmd)
            zero = m.group(1) or "L"
            if zero == "D":
                zero = "L"
            self.fmt = (zero, m.group(2), int(m.group(3)), int(m.group(4)), int(m.group(5)), int(m.group(6)))
            if m.group(2) == "I":
                self.warn("incremental notation (FS...I) is deprecated")
        elif code == "MO":
            unit = cmd[2:4]
            if unit not in ("MM", "IN"):
                raise GerberError("bad MO command %r" % cmd)
            self.units = unit
        elif code == "AD":
            self.define_aperture(cmd)
        elif code == "LP":
            self.dark = cmd[2:3] != "C"
        elif code == "LM":
            self.transform[0] = cmd[2:] or "N"
        elif code == "LR":
            self.transform[1] = float(cmd[2:] or 0.0)
        elif code == "LS":
            self.transform[2] = float(cmd[2:] or 1.0)
        elif code == "SR":
            self.step_repeat(cmd)
        elif code == "TF":
            name, _, value = cmd[2:].partition(",")
            if name == ".FileFunction":
                self.layer.file_function = value
            elif name == ".FilePolarity":
                self.layer.file_polarity = value
        elif code == "TO":
            name, _, value = cmd[2:].partition(",")
            if name == ".C":
                self.component = value.split(",")[0]
        elif code == "TD":
            name = cmd[2:]
            if name in ("", ".C"):
                self.component = None
        elif code in ("TA", "LN", "IN"):
            pass
        elif code == "IP":
            if cmd[2:5] == "NEG":
                self.warn("IPNEG (negative image polarity) is deprecated and not supported")
        elif code in ("AS", "MI", "OF", "SF", "IR"):
            if cmd not in ("ASAXBY", "MIA0B0", "OFA0B0", "SFA1B1", "IR0", "OFA0.0B0.0", "SFA1.0B1.0"):
                self.warn("deprecated %s command %r ignored" % (code, cmd))
        else:
            self.warn("unknown extended command %r ignored" % cmd)

    def define_aperture(self, cmd):
        m = _AD_RE.match(cmd)
        if not m:
            raise GerberError("bad AD command %r" % cmd)
        code = int(m.group(1))
        template = m.group(2)
        params = [float(v) for v in m.group(3).split("X")] if m.group(3) else []
        s = self.scale()
        macro = None
        if template in ("C", "R", "O"):
            params = [v * s for v in params]
        elif template == "P":
            params = [params[i] * s if i in (0, 3) else params[i] for i in range(len(params))]
        else:
            macro = self.macros.get(template)
            if macro is None:
                raise GerberError("AD D%d references undefined macro %r" % (code, template))
            if s != 1.0:
                macro = _scaled_macro(macro, s)
        ap = Aperture(code, template, params, macro)
        self.apertures[code] = ap
        self.layer.apertures[code] = ap

    def step_repeat(self, cmd):
        self.close_step_repeat()
        m = re.match(r"^SR(?:X(\d+)Y(\d+)I([\d.+-]+)J([\d.+-]+))?$", cmd)
        if not m:
            raise GerberError("bad SR command %r" % cmd)
        if m.group(1):
            nx, ny = int(m.group(1)), int(m.group(2))
            dx, dy = float(m.group(3)) * self.scale(), float(m.group(4)) * self.scale()
            if nx > 1 or ny > 1:
                self.sr = (len(self.layer.features), nx, ny, dx, dy)

    def close_step_repeat(self):
        if self.sr is None:
            return
        start, nx, ny, dx, dy = self.sr
        block = self.layer.features[start:]
        del self.layer.features[start:]
        for i in range(nx):
            for j in range(ny):
                for f in block:
                    self.layer.features.append(f if i == 0 and j == 0 else f.translated(i * dx, j * dy))
        self.sr = None

    # -- word commands
    def word(self, cmd):
        if not cmd:
            return
        if cmd.startswith("G04") or cmd.startswith("G4 ") or cmd == "G4":
            return
        m = re.match(r"^G0*(\d+)", cmd)
        if m:
            gcode = int(m.group(1))
            rest = cmd[m.end() :]
            if gcode in (1, 2, 3):
                self.interp = gcode
            elif gcode == 74:
                self.quadrant = "single"
            elif gcode == 75:
                self.quadrant = "multi"
            elif gcode == 36:
                self.region = True
                self.contour = []
                self.contours = []
            elif gcode == 37:
                self.end_region()
            elif gcode in (54, 55):
                pass  # deprecated prefix for Dnn / flash
            elif gcode == 70:
                self.units = "IN"
            elif gcode == 71:
                self.units = "MM"
            elif gcode == 90:
                if self.fmt:
                    self.fmt = (self.fmt[0], "A") + self.fmt[2:]
            elif gcode == 91:
                if self.fmt:
                    self.fmt = (self.fmt[0], "I") + self.fmt[2:]
            else:
                self.warn("unknown G code G%02d ignored" % gcode)
            if rest:
                self.word(rest)
            return
        if cmd[0] == "M":
            if cmd in ("M02", "M2", "M00", "M0", "M01", "M1"):
                self.done = cmd in ("M02", "M2", "M00", "M0")
                return
            self.warn("unknown M code %r ignored" % cmd)
            return
        if cmd[0] == "D" and re.match(r"^D0*(\d+)$", cmd):
            dcode = int(cmd[1:])
            if dcode >= 10:
                if dcode not in self.apertures:
                    raise GerberError("aperture D%d selected before definition" % dcode)
                self.current_ap = self.apertures[dcode]
                return
            self.operation(dcode, {})
            return
        coords = {}
        pos = 0
        for m in _COORD_RE.finditer(cmd):
            if m.start() != pos:
                break
            coords[m.group(1)] = m.group(2)
            pos = m.end()
        rest = cmd[pos:]
        dm = re.match(r"^D0*(\d+)$", rest)
        if dm:
            self.operation(int(dm.group(1)), coords)
        elif rest == "" and coords:
            if self.last_op is None:
                self.warn("coordinate block without D code and no previous operation ignored")
            else:
                self.operation(self.last_op, coords)
        else:
            self.warn("unknown command %r ignored" % cmd)

    def operation(self, dcode, coords):
        incremental = self.fmt is not None and self.fmt[1] == "I"
        nx = self.coord("X", coords["X"]) if "X" in coords else None
        ny = self.coord("Y", coords["Y"]) if "Y" in coords else None
        if incremental:
            nx = self.x + (nx or 0.0)
            ny = self.y + (ny or 0.0)
        else:
            nx = self.x if nx is None else nx
            ny = self.y if ny is None else ny
        i = self.coord("I", coords["I"]) if "I" in coords else 0.0
        j = self.coord("J", coords["J"]) if "J" in coords else 0.0
        start = (self.x, self.y)
        end = (nx, ny)
        self.last_op = dcode
        if dcode == 1:
            seg = self.make_segment(start, end, i, j)
            if self.region:
                if not self.contour:
                    self.contour = []
                self.contour.append(seg)
            else:
                if self.current_ap is None:
                    raise GerberError("D01 without a selected aperture")
                self.layer.features.append(
                    Feature(
                        "arc" if seg.kind == "arc" else "line",
                        self.dark,
                        self.current_ap,
                        None,
                        [seg],
                        self.component,
                    )
                )
        elif dcode == 2:
            if self.region:
                self.close_contour()
        elif dcode == 3:
            if self.region:
                raise GerberError("D03 flash inside a region statement")
            if self.current_ap is None:
                raise GerberError("D03 without a selected aperture")
            self.layer.features.append(
                Feature("flash", self.dark, self.current_ap, end, [], self.component, tuple(self.transform))
            )
        else:
            self.warn("unknown operation D%02d ignored" % dcode)
        self.x, self.y = nx, ny

    def make_segment(self, start, end, i, j):
        if self.interp == 1:
            return g.Segment("line", start, end)
        cw = self.interp == 2
        if self.quadrant == "multi":
            center = (start[0] + i, start[1] + j)
        else:
            center = self.single_quadrant_center(start, end, abs(i), abs(j), cw)
        return g.Segment("arc", start, end, center, cw)

    def single_quadrant_center(self, start, end, i, j, cw):
        best = None
        for sx in (1, -1):
            for sy in (1, -1):
                c = (start[0] + sx * i, start[1] + sy * j)
                sweep = abs(g.arc_sweep(start, end, c, cw, full_if_closed=False))
                if sweep > math.pi / 2 + 1e-6:
                    continue
                err = abs(math.dist(start, c) - math.dist(end, c))
                if best is None or err < best[0]:
                    best = (err, c)
        if best is None:
            self.warn("G74 arc without valid centre; using first candidate")
            return (start[0] + i, start[1] + j)
        return best[1]

    def close_contour(self):
        if self.contour:
            first = self.contour[0].start
            last = self.contour[-1].end
            if math.dist(first, last) > 1e-6:
                self.warn("region contour not closed; closed with a line")
                self.contour.append(g.Segment("line", last, first))
            self.contours.append(self.contour)
        self.contour = []

    def end_region(self):
        self.close_contour()
        self.region = False
        if self.contours:
            self.layer.features.append(Feature("region", self.dark, None, None, self.contours, self.component))
        self.contours = []

    def finish(self):
        if self.region:
            self.warn("region not closed by G37 at end of file")
            self.end_region()
        self.close_step_repeat()
        if not self.done:
            self.warn("missing M02 end-of-file")


def _scaled_macro(macro, s):
    """Inch macros: wrap so every evaluated ring is scaled to mm."""

    class _Scaled(Macro):
        def evaluate(self, params, tol=g.DEFAULT_TOL, warnings=None):
            shapes = Macro.evaluate(self, params, tol / s, warnings)
            return [(exp, [(x * s, y * s) for x, y in ring]) for exp, ring in shapes]

    return _Scaled(macro.name, macro.statements)


def parse_gerber(text, tol=g.DEFAULT_TOL):
    """Parse Gerber text into a GerberLayer (units: mm)."""
    p = _Parser(tol)
    for kind, body in tokenize(text):
        if p.done:
            break
        if kind == "ext":
            p.extended(body)
        else:
            p.word(body)
    p.finish()
    return p.layer


def parse_gerber_file(path, tol=g.DEFAULT_TOL):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return parse_gerber(fh.read(), tol)


# ------------------------------------------------------------- outline


@dataclass
class Outline:
    """Board outline from a profile layer: closed loops of centre-line segments."""

    loops: list
    warnings: list = field(default_factory=list)

    def rings(self, tol=g.DEFAULT_TOL):
        return [g.path_ring(loop, tol) for loop in self.loops]

    def outer_index(self, tol=g.DEFAULT_TOL):
        rings = self.rings(tol)
        if not rings:
            return None
        return max(range(len(rings)), key=lambda k: g.ring_area(rings[k]))

    def outer_ring(self, tol=g.DEFAULT_TOL):
        k = self.outer_index(tol)
        return None if k is None else self.rings(tol)[k]

    def bbox(self, tol=g.DEFAULT_TOL):
        ring = self.outer_ring(tol)
        return None if ring is None else g.bbox(ring)


def extract_outline(layer, join_tol=1e-3):
    """Chain the centre lines of all draws (and region contours) of a profile
    layer into closed loops. The aperture width is ignored."""
    segments = []
    loops = []
    for f in layer.features:
        if f.kind in ("line", "arc"):
            segments.extend(f.segments)
        elif f.kind == "region":
            loops.extend([list(c) for c in f.segments])
    closed, open_chains = g.chain_segments(segments, join_tol)
    warnings = []
    if open_chains:
        warnings.append("outline: %d open chain(s) ignored" % len(open_chains))
    return Outline(loops + closed, warnings)
