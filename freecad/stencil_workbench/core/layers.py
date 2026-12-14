# SPDX-License-Identifier: LGPL-2.1-or-later
"""Layer auto-detection for a directory of fabrication files.

Precedence per file: Gerber job file (.gbrjob FilesAttributes) > X2 file
attribute inside the file (%TF.FileFunction% or `; #@! TF.FileFunction` in
Excellon) > file name (KiCad layer names and Protel extensions). The result
is a plain role -> path mapping the user can override.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

ROLES = (
    "paste_top",
    "paste_bottom",
    "outline",
    "drill_pth",
    "drill_npth",
    "drill",
    "copper_top",
    "copper_bottom",
    "silk_top",
    "silk_bottom",
    "mask_top",
    "mask_bottom",
)

ROLE_LABELS = {
    "paste_top": "Paste top",
    "paste_bottom": "Paste bottom",
    "outline": "Board outline",
    "drill_pth": "Drill PTH",
    "drill_npth": "Drill NPTH",
    "drill": "Drill (mixed)",
    "copper_top": "Copper top",
    "copper_bottom": "Copper bottom",
    "silk_top": "Silkscreen top",
    "silk_bottom": "Silkscreen bottom",
    "mask_top": "Solder mask top",
    "mask_bottom": "Solder mask bottom",
}

GERBER_EXTS = (".gbr", ".ger", ".pho", ".art", ".gtp", ".gbp", ".gm1", ".gm", ".gml", ".gko", ".gtl", ".gbl",
               ".gto", ".gbo", ".gts", ".gbs", ".gm2", ".gm3")
DRILL_EXTS = (".drl", ".xln", ".exc", ".drd", ".nc")

# (role, regex on the lower-case file name); first match wins.
_NAME_RULES = (
    ("paste_top", r"(f[_.]paste|top[_ -]?paste|paste[_ -]?top|\.gtp$|\.crc$)"),
    ("paste_bottom", r"(b[_.]paste|bot(tom)?[_ -]?paste|paste[_ -]?bot(tom)?|\.gbp$|\.crs$)"),
    ("outline", r"(edge[_.]cuts|outline|profile|\.gm1$|\.gko$|\.gm$|\.gml$)"),
    ("copper_top", r"(f[_.]cu\b|f[_.]cu\.|top[_ -]?copper|copper[_ -]?top|\.gtl$|\.cmp$)"),
    ("copper_bottom", r"(b[_.]cu\b|b[_.]cu\.|bot(tom)?[_ -]?copper|copper[_ -]?bot(tom)?|\.gbl$|\.sol$)"),
    ("silk_top", r"(f[_.]silk|top[_ -]?silk|silk[_ -]?top|\.gto$|\.plc$)"),
    ("silk_bottom", r"(b[_.]silk|bot(tom)?[_ -]?silk|silk[_ -]?bot(tom)?|\.gbo$|\.pls$)"),
    ("mask_top", r"(f[_.]mask|top[_ -]?mask|mask[_ -]?top|\.gts$|\.stc$)"),
    ("mask_bottom", r"(b[_.]mask|bot(tom)?[_ -]?mask|mask[_ -]?bot(tom)?|\.gbs$|\.sts$)"),
)


@dataclass
class LayerSet:
    files: dict = field(default_factory=dict)  # role -> absolute path
    how: dict = field(default_factory=dict)  # role -> 'gbrjob' | 'x2' | 'filename' | 'user'
    board_thickness: float = None
    project: str = None
    warnings: list = field(default_factory=list)

    def get(self, role):
        return self.files.get(role)

    def drill_files(self):
        """[(path, default_plated)] for every detected drill file."""
        out = []
        for role, plated in (("drill_pth", True), ("drill_npth", False), ("drill", None)):
            if self.files.get(role):
                out.append((self.files[role], plated))
        return out


def role_from_file_function(ff):
    """Map an X2 .FileFunction value (Gerber or job-file style) to a role."""
    if not ff:
        return None
    parts = [p.strip() for p in ff.split(",")]
    kind = parts[0].lower()
    side = parts[-1].lower() if len(parts) > 1 else ""
    top = side.startswith("top")
    bot = side.startswith("bot")
    if kind in ("paste", "solderpaste"):
        return "paste_top" if top else "paste_bottom" if bot else None
    if kind == "profile":
        return "outline"
    if kind == "copper":
        return "copper_top" if top else "copper_bottom" if bot else None
    if kind == "legend":
        return "silk_top" if top else "silk_bottom" if bot else None
    if kind == "soldermask":
        return "mask_top" if top else "mask_bottom" if bot else None
    if kind == "plated":
        return "drill_pth"
    if kind == "nonplated":
        return "drill_npth"
    if kind == "mixedplating":
        return "drill"
    return None


def role_from_filename(name):
    low = os.path.basename(name).lower()
    ext = os.path.splitext(low)[1]
    if ext in DRILL_EXTS:
        if "npth" in low or "nonplated" in low or "non-plated" in low:
            return "drill_npth"
        if "pth" in low or "plated" in low:
            return "drill_pth"
        return "drill"
    if ext not in GERBER_EXTS:
        return None
    for role, pattern in _NAME_RULES:
        if re.search(pattern, low):
            return role
    return None


def read_x2_file_function(path, max_lines=60):
    """FileFunction from the file header (Gerber %TF% or Excellon comment)."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if i >= max_lines:
                    break
                m = re.search(r"TF\.FileFunction,([^*%\r\n]*)", line)
                if m:
                    return m.group(1).strip()
    except OSError:
        return None
    return None


def read_job_file(path):
    """(role -> filename, board thickness, project name) from a .gbrjob."""
    with open(path, "r", encoding="utf-8") as fh:
        job = json.load(fh)
    roles = {}
    for item in job.get("FilesAttributes", []):
        role = role_from_file_function(item.get("FileFunction"))
        if role and item.get("Path") and role not in roles:
            roles[role] = item["Path"]
    specs = job.get("GeneralSpecs", {})
    thickness = specs.get("BoardThickness")
    project = (specs.get("ProjectId") or {}).get("Name")
    return roles, (float(thickness) if thickness else None), project


def detect_layers(path):
    """Detect fabrication layers in a directory (or from a .gbrjob / any file
    inside the directory)."""
    if os.path.isfile(path):
        directory = os.path.dirname(os.path.abspath(path))
        job = path if path.lower().endswith(".gbrjob") else None
    else:
        directory = os.path.abspath(path)
        job = None
    result = LayerSet()
    names = sorted(os.listdir(directory))
    if job is None:
        jobs = [n for n in names if n.lower().endswith(".gbrjob")]
        if len(jobs) > 1:
            result.warnings.append("several .gbrjob files, using %s" % jobs[0])
        job = os.path.join(directory, jobs[0]) if jobs else None
    if job:
        try:
            roles, thickness, project = read_job_file(job)
        except (OSError, ValueError) as exc:
            result.warnings.append("could not read %s: %s" % (os.path.basename(job), exc))
        else:
            result.board_thickness = thickness
            result.project = project
            for role, rel in roles.items():
                full = os.path.join(directory, rel)
                if os.path.isfile(full):
                    result.files[role] = full
                    result.how[role] = "gbrjob"
                else:
                    result.warnings.append("job file lists missing %s" % rel)
    for name in names:
        full = os.path.join(directory, name)
        if not os.path.isfile(full) or full in result.files.values():
            continue
        ext = os.path.splitext(name.lower())[1]
        if ext not in GERBER_EXTS and ext not in DRILL_EXTS:
            continue
        role = role_from_file_function(read_x2_file_function(full))
        how = "x2"
        if role is None:
            role = role_from_filename(name)
            how = "filename"
        if role is None or role in result.files:
            continue
        result.files[role] = full
        result.how[role] = how
    if result.project is None:
        stem = None
        for role in ("paste_top", "outline", "copper_top"):
            if role in result.files:
                stem = os.path.basename(result.files[role])
                break
        if stem:
            result.project = re.split(r"[-_.](f|b|edge)[_.]", stem, flags=re.I)[0] or None
    return result
