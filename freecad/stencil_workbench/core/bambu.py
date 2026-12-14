# SPDX-License-Identifier: LGPL-2.1-or-later
"""Bambu Studio project (3MF) export for printed stencils (no FreeCAD).

The project carries Bambu Studio's own system presets, read from the
installed Bambu Studio at export time (they are not bundled: Bambu's
profiles are AGPL), flattened the way Bambu Studio flattens them
(`inherits` chain, then `include` templates, then the preset's own keys),
plus a fixed set of stencil overrides:

* layer height = the stencil's LayerHeight; first layer = LayerHeight too,
  so the plate is exactly LayerHeight x LayerCount, or, with a raft, the
  raft's first layer is RaftFirstLayerHeight and the plate layers stay at
  LayerHeight;
* 100 % infill, two Arachne walls, no supports, no brim (optional), top
  ironing (optional), seams at the back, slow walls and first layer;
* xy_hole/contour compensation and elephant-foot compensation 0: openings
  are compensated in the model (PrintXYCompensation), calibrated with the
  calibration plate printed with this same profile.

Every override is listed in `different_settings_to_system`, the way Bambu
Studio records changes to a system preset in its own projects (verified with
the command line slicer; the GUI was not tested). The writer produces the files a Bambu Studio project has: 3D model
with the mesh as a component object, Metadata/project_settings.config,
model_settings.config and slice_info.config.
"""

from __future__ import annotations

import datetime
import json
import os
import uuid
import zipfile
from dataclasses import dataclass
from xml.sax.saxutils import quoteattr

VENDOR = "BBL"


@dataclass(frozen=True)
class Printer:
    machine: str  # Bambu Studio machine preset
    process: str  # base process preset the stencil overrides are applied to


PRINTERS = {
    "P1S": Printer("Bambu Lab P1S 0.4 nozzle", "0.20mm Standard @BBL X1C"),
    "P1P": Printer("Bambu Lab P1P 0.4 nozzle", "0.20mm Standard @BBL P1P"),
}
# Base names; the preset compatible with the printer is looked up in the profiles.
FILAMENTS = ("Bambu PETG Basic", "Generic PETG", "Bambu PETG HF", "Generic PETG HF")
# curr_bed_type -> filament bed temperature key (and key + "_initial_layer")
PLATES = {
    "Textured PEI Plate": "textured_plate_temp",
    "High Temp Plate": "hot_plate_temp",
    "Engineering Plate": "eng_plate_temp",
    "Cool Plate": "cool_plate_temp",
}
DEFAULT_PLATE = "Textured PEI Plate"
DEFAULT_RAFT_LAYERS = 3
DEFAULT_RAFT_FIRST_LAYER = 0.2
DEFAULT_RAFT_CONTACT = 0.15
BRIM_WIDTH = 3.0

# Keys that describe a preset file, not a setting.
META_KEYS = frozenset((
    "type", "name", "inherits", "from", "setting_id", "instantiation", "include", "description",
    "compatible_printers", "compatible_printers_condition", "compatible_prints", "compatible_prints_condition",
    "renamed_from", "filament_id",
))
# Features of the printed object (not raft/support, skirt, brim or custom gcode).
OBJECT_FEATURES = frozenset((
    "Outer wall", "Inner wall", "Overhang wall", "Bottom surface", "Top surface", "Internal solid infill",
    "Sparse infill", "Gap infill", "Ironing", "Bridge", "Internal Bridge",
))
# Ironing extrudes a trickle: its LAYER_HEIGHT comment is the flow height, not the layer.
FULL_HEIGHT_FEATURES = OBJECT_FEATURES - {"Ironing"}


class ProfileError(Exception):
    """Bambu Studio profiles missing, or a preset combination they do not support."""


# ------------------------------------------------------------------ profiles


def profile_roots():
    """Directories that may hold Bambu Studio's system profiles (BBL.json and
    BBL/): the user's (updated by Bambu Studio) first, then the installation."""
    home = os.path.expanduser("~")
    roots = [
        os.path.join(home, "Library", "Application Support", "BambuStudio", "system"),
        "/Applications/BambuStudio.app/Contents/Resources/profiles",
        os.path.join(home, ".config", "BambuStudio", "system"),
        os.path.join(home, ".var", "app", "com.bambulab.BambuStudio", "config", "BambuStudio", "system"),
    ]
    appdata = os.environ.get("APPDATA")
    if appdata:
        roots.append(os.path.join(appdata, "BambuStudio", "system"))
    for env in ("ProgramFiles", "ProgramW6432"):
        if os.environ.get(env):
            roots.append(os.path.join(os.environ[env], "Bambu Studio", "resources", "profiles"))
    return roots


def _is_root(path):
    return os.path.isfile(os.path.join(path, VENDOR + ".json")) and os.path.isdir(os.path.join(path, VENDOR))


def find_profiles(explicit=""):
    """Profiles from `explicit` (a directory with BBL.json, or its BBL
    folder) or from the first standard location that has them."""
    if explicit:
        path = os.path.expanduser(explicit)
        for cand in (path, os.path.dirname(path.rstrip("/\\"))):
            if _is_root(cand):
                return Profiles(cand)
        raise ProfileError("no Bambu Studio profiles (%s.json and %s/) in %s" % (VENDOR, VENDOR, explicit))
    roots = profile_roots()
    for root in roots:
        if _is_root(root):
            return Profiles(root)
    raise ProfileError("Bambu Studio profiles not found (looked in: %s). Install Bambu Studio or set "
                       "BambuProfiles to the folder that holds BBL.json" % "; ".join(roots))


class Profiles:
    """Bambu Studio's BBL vendor profiles: index from BBL.json, presets
    flattened on demand."""

    def __init__(self, root):
        self.root = root
        with open(os.path.join(root, VENDOR + ".json"), encoding="utf-8") as fh:
            vendor = json.load(fh)
        self.version = vendor.get("version", "")
        self.paths = {}
        for kind, key in (("machine", "machine_list"), ("process", "process_list"), ("filament", "filament_list")):
            for entry in vendor.get(key, []):
                self.paths[(kind, entry["name"])] = os.path.join(root, VENDOR, entry["sub_path"])
        self._raw = {}

    def names(self, kind):
        return sorted(n for k, n in self.paths if k == kind)

    def raw(self, kind, name):
        key = (kind, name)
        if key not in self._raw:
            if key not in self.paths:
                raise ProfileError("Bambu Studio %s preset %r not found in %s" % (kind, name, self.root))
            with open(self.paths[key], encoding="utf-8") as fh:
                self._raw[key] = json.load(fh)
        return self._raw[key]

    def chain(self, kind, name):
        """The preset and its parents, leaf first."""
        out = []
        seen = set()
        while name:
            if name in seen:
                raise ProfileError("inheritance loop at %s preset %r" % (kind, name))
            seen.add(name)
            data = self.raw(kind, name)
            out.append(data)
            name = data.get("inherits", "")
        return out

    def lookup(self, kind, name, key, default=None):
        """A key as the preset defines or inherits it (also meta keys)."""
        for data in self.chain(kind, name):
            if key in data:
                return data[key]
        return default

    def resolve(self, kind, name, _stack=()):
        """All settings of a preset: parent first, then its include
        templates, then its own keys (meta keys dropped)."""
        if name in _stack:
            raise ProfileError("inheritance loop at %s preset %r" % (kind, name))
        stack = _stack + (name,)
        data = self.raw(kind, name)
        out = {}
        if data.get("inherits"):
            out.update(self.resolve(kind, data["inherits"], stack))
        includes = data.get("include", [])
        for inc in [includes] if isinstance(includes, str) else includes:
            out.update(self.resolve(kind, inc, stack))
        out.update((k, v) for k, v in data.items() if k not in META_KEYS)
        return out

    def is_compatible(self, kind, name, machine):
        return machine in (self.lookup(kind, name, "compatible_printers") or [])

    def find_filament(self, base, machine):
        """The instantiable filament preset named `base` or `base @...` that
        lists `machine`; the exact name first, then one naming the printer
        model, then alphabetical."""
        model = machine.replace("Bambu Lab ", "").split(" ")[0]  # 'P1S'
        cands = [
            n for n in self.names("filament")
            if (n == base or n.startswith(base + " @"))
            and str(self.raw("filament", n).get("instantiation", "")).lower() == "true"
            and self.is_compatible("filament", n, machine)
        ]
        if not cands:
            raise ProfileError("Bambu Studio has no %r filament preset for the %s (profiles %s)"
                               % (base, machine, self.version))
        cands.sort(key=lambda n: (n != base, model not in n, n))
        return cands[0]


# ------------------------------------------------------------- settings


@dataclass
class BambuOptions:
    printer: str = "P1S"
    filament: str = "Bambu PETG Basic"
    layer_height: float = 0.1
    layer_count: int = 2
    plate: str = DEFAULT_PLATE
    ironing: bool = True
    brim: bool = False
    raft: bool = False
    raft_layers: int = DEFAULT_RAFT_LAYERS
    raft_first_layer_height: float = DEFAULT_RAFT_FIRST_LAYER
    raft_contact_distance: float = DEFAULT_RAFT_CONTACT

    @property
    def first_layer_height(self):
        return self.raft_first_layer_height if self.raft else self.layer_height


def num(value):
    """Number as Bambu writes it: plain decimal, no trailing zeros."""
    text = ("%.6f" % float(value)).rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _like(current, value):
    """`value` in the shape of the preset's current value (per-variant lists)."""
    if isinstance(current, list):
        return [value] * max(1, len(current))
    return value


def validate(options):
    if options.printer not in PRINTERS:
        raise ProfileError("unknown printer %r (choose %s)" % (options.printer, ", ".join(PRINTERS)))
    if options.plate not in PLATES:
        raise ProfileError("unknown build plate %r" % options.plate)
    if options.layer_height <= 0 or options.layer_count < 1:
        raise ProfileError("layer height must be > 0 and layer count >= 1")
    if options.raft:
        if options.raft_layers < 1:
            raise ProfileError("a raft needs at least 1 layer")
        if not 0.05 <= options.raft_first_layer_height <= 0.6:
            raise ProfileError("RaftFirstLayerHeight %.3f mm is outside 0.05 to 0.6 mm" % options.raft_first_layer_height)
        if options.raft_contact_distance < 0:
            raise ProfileError("RaftContactDistance must be >= 0")


def stencil_overrides(process, options):
    """The stencil profile: process settings that replace the base preset's
    values. `process` is the flattened base process (for per-variant lists)."""
    speeds = {  # mm/s, slow enough for small openings and fine webs in PETG
        "outer_wall_speed": 60,
        "inner_wall_speed": 100,
        "top_surface_speed": 100,
        "internal_solid_infill_speed": 150,
        "sparse_infill_speed": 150,
        "gap_infill_speed": 50,
        "initial_layer_speed": 30,
        "initial_layer_infill_speed": 60,
    }
    out = {
        "layer_height": num(options.layer_height),
        "initial_layer_print_height": num(options.first_layer_height),
        "sparse_infill_density": "100%",
        "sparse_infill_pattern": "zig-zag",
        "wall_loops": "2",
        "wall_generator": "arachne",
        "enable_support": "0",
        "brim_type": "outer_only" if options.brim else "no_brim",
        "ironing_type": "top" if options.ironing else "no ironing",
        "seam_position": "back",
        "xy_hole_compensation": "0",
        "xy_contour_compensation": "0",
        "elefant_foot_compensation": "0",
        "raft_layers": str(options.raft_layers) if options.raft else "0",
    }
    if options.brim:
        out["brim_width"] = num(BRIM_WIDTH)
    if options.raft:
        out.update({
            "raft_contact_distance": num(options.raft_contact_distance),
            "support_interface_spacing": "0",  # dense raft top: flat stencil underside
            "support_interface_pattern": "rectilinear",
        })
    for key, value in speeds.items():
        out[key] = num(value)
    return {k: _like(process.get(k), v) for k, v in out.items()}


def plate_temperatures(filament, plate, filament_name):
    """Check that the filament preset has a bed temperature for the plate."""
    key = PLATES[plate]
    temps = list(filament.get(key) or []) + list(filament.get(key + "_initial_layer") or [])
    if not temps or any(str(t).strip() in ("", "0") for t in temps):
        raise ProfileError("Bambu Studio's %r preset has no bed temperature for the %s (Bambu does not support "
                           "this combination); choose another build plate" % (filament_name, plate))
    return temps


def project_config(profiles, options):
    """Flattened Bambu Studio project settings for the options. Returns
    (config, info) with the chosen preset names in info."""
    validate(options)
    printer = PRINTERS[options.printer]
    if not profiles.is_compatible("process", printer.process, printer.machine):
        raise ProfileError("process preset %r does not list the %s" % (printer.process, printer.machine))
    filament_name = profiles.find_filament(options.filament, printer.machine)
    machine = profiles.resolve("machine", printer.machine)
    process = profiles.resolve("process", printer.process)
    filament = profiles.resolve("filament", filament_name)
    plate_temperatures(filament, options.plate, filament_name)
    overrides = stencil_overrides(process, options)

    config = {}
    config.update(machine)
    config.update(process)
    config.update(filament)
    config.update(overrides)
    variants = filament.get("filament_extruder_variant") or ["Direct Drive Standard"]
    config.update({
        "name": "project_settings",
        "from": "project",
        "version": profiles.version,
        "printer_settings_id": printer.machine,
        "print_settings_id": printer.process,
        "filament_settings_id": [filament_name],
        "filament_ids": [profiles.lookup("filament", filament_name, "filament_id", "")],
        "print_compatible_printers": list(profiles.lookup("process", printer.process, "compatible_printers", [])),
        "inherits_group": ["", "", ""],
        # slots: process, each filament, printer
        "different_settings_to_system": [";".join(sorted(overrides)), "", ""],
        "filament_self_index": ["1"] * len(variants),
        "curr_bed_type": options.plate,
    })
    info = {
        "machine": printer.machine,
        "process": printer.process,
        "filament": filament_name,
        "profiles": profiles.root,
        "profiles_version": profiles.version,
        "overrides": sorted(overrides),
    }
    return config, info


def printable_area(config):
    """(xmin, ymin, xmax, ymax) of the bed from printable_area ['0x0', ...]."""
    pts = []
    for p in config.get("printable_area") or ["0x0", "256x0", "256x256", "0x256"]:
        x, _, y = str(p).partition("x")
        pts.append((float(x), float(y)))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


# ------------------------------------------------------------------ mesh


def place_mesh(vertices, flip=False):
    """Vertices centred on the origin (Bambu stores object meshes about
    their bounding-box centre). flip turns the part upside down (180 degrees
    about X, not a mirror). Returns (vertices, (size_x, size_y, size_z))."""
    pts = [(x, -y, -z) for x, y, z in vertices] if flip else list(vertices)
    if not pts:
        raise ValueError("empty mesh")
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    c = [(lo[i] + hi[i]) / 2.0 for i in range(3)]
    return [(x - c[0], y - c[1], z - c[2]) for x, y, z in pts], tuple(hi[i] - lo[i] for i in range(3))


def fit_warnings(size, bed):
    xmin, ymin, xmax, ymax = bed
    if size[0] > xmax - xmin or size[1] > ymax - ymin:
        return ["the part (%.1f x %.1f mm) is larger than the %.0f x %.0f mm bed"
                % (size[0], size[1], xmax - xmin, ymax - ymin)]
    return []


# ------------------------------------------------------------------ writer

NS_CORE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
NS_PROD = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
NS_BBS = "http://schemas.bambulab.com/package/2021"
REL_3DMODEL = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"
MODEL_HEADER = (
    '<model unit="millimeter" xml:lang="en-US" xmlns="%s" xmlns:BambuStudio="%s" xmlns:p="%s" '
    'requiredextensions="p">' % (NS_CORE, NS_BBS, NS_PROD)
)
OBJECT_PATH = "3D/Objects/object_1.model"
CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
 <Default Extension="png" ContentType="image/png"/>
 <Default Extension="gcode" ContentType="text/x.gcode"/>
</Types>
"""


def _rels(target):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        ' <Relationship Target="/%s" Id="rel-1" Type="%s"/>\n'
        "</Relationships>\n" % (target, REL_3DMODEL)
    )


def _uuid():
    return str(uuid.uuid4())


def object_model(vertices, triangles):
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        MODEL_HEADER,
        ' <metadata name="BambuStudio:3mfVersion">1</metadata>',
        " <resources>",
        '  <object id="1" p:UUID="%s" type="model">' % _uuid(),
        "   <mesh>",
        "    <vertices>",
    ]
    out.extend('     <vertex x="%s" y="%s" z="%s"/>' % (num(x), num(y), num(z)) for x, y, z in vertices)
    out.append("    </vertices>")
    out.append("    <triangles>")
    out.extend('     <triangle v1="%d" v2="%d" v3="%d"/>' % tuple(t) for t in triangles)
    out.extend(["    </triangles>", "   </mesh>", "  </object>", " </resources>", " <build/>", "</model>", ""])
    return "\n".join(out)


def main_model(name, version, translation):
    today = datetime.date.today().isoformat()
    meta = [
        ("Application", "BambuStudio-" + version),  # Bambu Studio loads project settings only from its own 3MFs
        ("BambuStudio:3mfVersion", "1"),
        ("CreationDate", today),
        ("ModificationDate", today),
        ("Title", name),
    ]
    out = ['<?xml version="1.0" encoding="UTF-8"?>', MODEL_HEADER]
    out.extend(' <metadata name="%s">%s</metadata>' % (k, quoteattr(v)[1:-1]) for k, v in meta)
    out.extend([
        " <resources>",
        '  <object id="2" p:UUID="%s" type="model">' % _uuid(),
        "   <components>",
        '    <component p:path="/%s" objectid="1" p:UUID="%s" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>'
        % (OBJECT_PATH, _uuid()),
        "   </components>",
        "  </object>",
        " </resources>",
        ' <build p:UUID="%s">' % _uuid(),
        '  <item objectid="2" p:UUID="%s" transform="1 0 0 0 1 0 0 0 1 %s %s %s" printable="1"/>'
        % ((_uuid(),) + tuple(num(v) for v in translation)),
        " </build>",
        "</model>",
        "",
    ])
    return "\n".join(out)


def model_settings(name, face_count):
    q = quoteattr(name)
    return """<?xml version="1.0" encoding="UTF-8"?>
<config>
  <object id="2">
    <metadata key="name" value=%s/>
    <metadata key="extruder" value="1"/>
    <metadata face_count="%d"/>
    <part id="1" subtype="normal_part">
      <metadata key="name" value=%s/>
      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>
      <mesh_stat face_count="%d" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>
    </part>
  </object>
  <plate>
    <metadata key="plater_id" value="1"/>
    <metadata key="plater_name" value=""/>
    <metadata key="locked" value="false"/>
    <model_instance>
      <metadata key="object_id" value="2"/>
      <metadata key="instance_id" value="0"/>
      <metadata key="identify_id" value="1"/>
    </model_instance>
  </plate>
  <assemble>
  </assemble>
</config>
""" % (q, face_count, q, face_count)


def slice_info(version):
    return """<?xml version="1.0" encoding="UTF-8"?>
<config>
  <header>
    <header_item key="X-BBL-Client-Type" value="slicer"/>
    <header_item key="X-BBL-Client-Version" value=%s/>
  </header>
</config>
""" % quoteattr(version)


def write_project(path, vertices, triangles, config, name, flip=False):
    """Write a Bambu Studio project: the mesh (any placement) lying flat,
    centred on the bed. Returns (size, warnings)."""
    verts, size = place_mesh(vertices, flip)
    bed = printable_area(config)
    translation = ((bed[0] + bed[2]) / 2.0, (bed[1] + bed[3]) / 2.0, size[2] / 2.0)
    version = config.get("version", "")
    files = [
        ("[Content_Types].xml", CONTENT_TYPES),
        ("_rels/.rels", _rels("3D/3dmodel.model")),
        ("3D/3dmodel.model", main_model(name, version, translation)),
        ("3D/_rels/3dmodel.model.rels", _rels(OBJECT_PATH)),
        (OBJECT_PATH, object_model(verts, triangles)),
        ("Metadata/project_settings.config", json.dumps(config, indent=4, sort_keys=True) + "\n"),
        ("Metadata/model_settings.config", model_settings(name, len(triangles))),
        ("Metadata/slice_info.config", slice_info(version)),
    ]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for arcname, text in files:
            zf.writestr(arcname, text)
    return size, fit_warnings(size, bed)


# ------------------------------------------------------- slice checking


@dataclass
class Layer:
    z: float
    height: float  # step from the previous layer (includes a raft contact gap)
    features: dict  # feature -> extrusion layer height


def _is_extrusion(line):
    """G1/G2/G3 with an XY move and a positive E (not a retract/unretract)."""
    if not line.startswith(("G1 ", "G2 ", "G3 ")):
        return False
    words = line.split(";")[0].split()
    has_xy = any(w[0] in "XY" for w in words[1:])
    e = [w for w in words[1:] if w[0] == "E"]
    try:
        return has_xy and bool(e) and float(e[0][1:]) > 0
    except ValueError:
        return False


def gcode_layers(text):
    """Layers of a Bambu Studio gcode file: Z, layer step and the extrusion
    height of each feature extruded in the layer. Parsed from the
    CHANGE_LAYER, Z_HEIGHT, FEATURE and LAYER_HEIGHT comments: a LAYER_HEIGHT
    right after CHANGE_LAYER is the layer step (it includes a raft contact
    gap), later ones set the extrusion height. A feature continues across
    layer changes until the next FEATURE comment."""
    layers = []
    current = None
    feature = None
    height = None
    after_change = False
    for line in text.splitlines():
        if line.startswith("; "):
            if line == "; CHANGE_LAYER":
                after_change = True
                continue
            key, _, value = line[2:].partition(":")
            value = value.strip()
            if key == "Z_HEIGHT" and after_change:
                current = Layer(float(value), 0.0, {})
                layers.append(current)
            elif key == "LAYER_HEIGHT" and current is not None:
                height = float(value)
                if after_change:
                    current.height = height
                    after_change = False
            elif key == "FEATURE":
                feature = value
        elif current is not None and feature and _is_extrusion(line):
            current.features.setdefault(feature, height)
    return layers


def gcode_header_layers(text):
    for line in text.splitlines():
        if line.startswith("; total layer number:"):
            return int(line.split(":")[1])
    return None


def gcode_config(text):
    """Settings from the CONFIG_BLOCK of a Bambu Studio gcode file."""
    out = {}
    inside = False
    for line in text.splitlines():
        if line == "; CONFIG_BLOCK_START":
            inside = True
        elif line == "; CONFIG_BLOCK_END":
            break
        elif inside and line.startswith("; ") and " = " in line:
            key, _, value = line[2:].partition(" = ")
            out[key] = value
    return out


def check_slice(text, layer_height, object_layers, raft_layers=0, first_layer_height=None, ironing=None,
                overrides=None, tol=1e-3):
    """Compare a sliced gcode with the intended stencil print. Returns a
    list of problems (empty when it matches)."""
    problems = []
    layers = gcode_layers(text)
    total = gcode_header_layers(text)
    if total != raft_layers + object_layers:
        problems.append("total layers %s != %d raft + %d object" % (total, raft_layers, object_layers))
    if len(layers) != total:
        problems.append("%d layer changes for %s layers" % (len(layers), total))
    obj = [la for la in layers if OBJECT_FEATURES & set(la.features)]
    raft = [la for la in layers if not (OBJECT_FEATURES & set(la.features)) and any(f.startswith("Support") for f in la.features)]
    if len(obj) != object_layers:
        problems.append("%d object layers, expected %d" % (len(obj), object_layers))
    if len(raft) != raft_layers:
        problems.append("%d raft layers, expected %d" % (len(raft), raft_layers))
    for la in obj:
        bad = {f: h for f, h in la.features.items() if f in FULL_HEIGHT_FEATURES and abs(h - layer_height) > tol}
        if bad:
            problems.append("object layer at z %.3f has heights %s, expected %s" % (la.z, bad, num(layer_height)))
    if obj and len(obj) > 1:
        steps = [b.z - a.z for a, b in zip(obj, obj[1:], strict=False)]
        if any(abs(s - layer_height) > tol for s in steps):
            problems.append("object layer steps %s, expected %s" % ([num(s) for s in steps], num(layer_height)))
    if first_layer_height is not None and layers and abs(layers[0].z - first_layer_height) > tol:
        problems.append("first layer at z %.3f, expected %s" % (layers[0].z, num(first_layer_height)))
    if raft_layers and obj and any(OBJECT_FEATURES & set(la.features) for la in layers[:raft_layers]):
        problems.append("object printed within the raft layers")
    if not raft_layers and any(f.startswith("Support") for la in layers for f in la.features):
        problems.append("support/raft extrusions without a raft")
    if ironing is not None and obj:
        ironed = "Ironing" in obj[-1].features
        if ironed != ironing:
            problems.append("top layer ironing %s, expected %s" % (ironed, ironing))
    if overrides:
        cfg = gcode_config(text)
        for key, value in overrides.items():
            want = ",".join(value) if isinstance(value, list) else value
            if cfg.get(key) != want and not (isinstance(value, list) and cfg.get(key) == value[0]):
                problems.append("config %s = %r, expected %r" % (key, cfg.get(key), want))
    return problems
