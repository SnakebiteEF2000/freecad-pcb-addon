# SPDX-License-Identifier: LGPL-2.1-or-later
"""Bambu Studio project export of a printed stencil or a calibration plate:
the "Bambu" property group and the export itself (see core/bambu.py)."""

from __future__ import annotations

from ..core import bambu as bb
from .props import add_property

PROPERTY_NAMES = ("Printer", "Filament", "BuildPlate", "Ironing", "Brim", "UseRaft", "RaftLayers",
                  "RaftFirstLayerHeight", "RaftContactDistance", "BambuProfiles")
RAFT_PROPERTIES = ("RaftLayers", "RaftFirstLayerHeight", "RaftContactDistance")


def ensure_properties(obj):
    """Add the Bambu export properties (idempotent)."""
    a = add_property
    enums = (
        ("Printer", "Bambu Lab printer with a 0.4 mm nozzle", list(bb.PRINTERS)),
        ("Filament", "Filament preset (the one Bambu Studio offers for the printer)", list(bb.FILAMENTS)),
        ("BuildPlate", "Build plate; sets Bambu's plate type and the filament's bed temperature for it. On the "
                       "textured plate the stencil underside is textured unless a raft is used", list(bb.PLATES)),
    )
    for name, doc, items in enums:
        if name not in obj.PropertiesList:
            a(obj, "App::PropertyEnumeration", name, "Bambu", doc, items)
    a(obj, "App::PropertyBool", "Ironing", "Bambu", "Iron the top surface (the squeegee side)", True)
    a(obj, "App::PropertyBool", "Brim", "Bambu", "%g mm outer brim (off: no brim)" % bb.BRIM_WIDTH, False)
    a(obj, "App::PropertyBool", "UseRaft", "Bambu",
      "Print on a raft: smooth, flat underside on a textured plate, but a rougher underside contact and a "
      "longer print. The stencil layers stay LayerHeight x LayerCount", False)
    a(obj, "App::PropertyInteger", "RaftLayers", "Bambu", "Raft layers (UseRaft)", bb.DEFAULT_RAFT_LAYERS)
    a(obj, "App::PropertyLength", "RaftFirstLayerHeight", "Bambu",
      "Height of the raft's first layer on the plate (UseRaft); the stencil layers keep LayerHeight",
      bb.DEFAULT_RAFT_FIRST_LAYER)
    a(obj, "App::PropertyLength", "RaftContactDistance", "Bambu",
      "Gap between the raft top and the stencil underside (UseRaft): larger releases more easily, smaller is "
      "flatter", bb.DEFAULT_RAFT_CONTACT)
    a(obj, "App::PropertyPath", "BambuProfiles", "Bambu",
      "Folder with Bambu Studio's BBL.json (empty: the installed Bambu Studio)", "")


def set_modes(obj, hidden=False):
    """Hide the group (metal stencils, linked calibration plates); raft
    settings are read-only without a raft."""
    raft = bool(getattr(obj, "UseRaft", False))
    for name in PROPERTY_NAMES:
        if name in obj.PropertiesList:
            mode = 2 if hidden else (1 if name in RAFT_PROPERTIES and not raft else 0)
            obj.setEditorMode(name, mode)


def settings_source(obj):
    """The object whose layer and Bambu settings an export uses: a linked
    stencil for calibration plates, else the object itself."""
    linked = getattr(obj, "Stencil", None) if getattr(obj, "Type", "") == "StencilCalibration" else None
    return linked if linked is not None else obj


def _value(q):
    return float(q.Value) if hasattr(q, "Value") else float(q)


def options(obj):
    src = settings_source(obj)
    if getattr(src, "StencilType", "Printed") != "Printed":
        raise ValueError("the Bambu export is for printed stencils (StencilType Printed)")
    return bb.BambuOptions(
        printer=src.Printer,
        filament=src.Filament,
        layer_height=_value(src.LayerHeight),
        layer_count=int(src.LayerCount),
        plate=src.BuildPlate,
        ironing=bool(src.Ironing),
        brim=bool(src.Brim),
        raft=bool(src.UseRaft),
        raft_layers=int(src.RaftLayers),
        raft_first_layer_height=_value(src.RaftFirstLayerHeight),
        raft_contact_distance=_value(src.RaftContactDistance),
    )


def export_project(obj, path):
    """Write a Bambu Studio project of a printed stencil or calibration
    plate. Parts with features below the plate (pocket, rim, pegs) are turned
    over so the plate top lies on the bed. Returns an info dict (presets,
    layers, orientation, warnings)."""
    from . import export

    opts = options(obj)
    profiles = bb.find_profiles(settings_source(obj).BambuProfiles)
    config, info = bb.project_config(profiles, opts)
    shape = export._solid_shape(obj)
    flip = shape.BoundBox.ZMin < -1e-6
    points, facets = export.mesh_of(obj).Topology
    vertices = [(p.x, p.y, p.z) for p in points]
    size, warnings = bb.write_project(path, vertices, facets, config, obj.Label, flip=flip)
    info.update(
        path=path,
        printer=opts.printer,
        layer_height=opts.layer_height,
        layer_count=opts.layer_count,
        first_layer_height=opts.first_layer_height,
        raft_layers=opts.raft_layers if opts.raft else 0,
        ironing=opts.ironing,
        plate=opts.plate,
        flipped=flip,
        size=list(size),
        object_layers=int(round(size[2] / opts.layer_height)),
        overrides={k: config[k] for k in info["overrides"]},
        warnings=warnings,
    )
    return info


def describe(info):
    """One-line summary for the console."""
    text = "%s + %s + %s, %s, layers %d x %s mm" % (
        info["machine"], info["process"], info["filament"], info["plate"], info["layer_count"],
        bb.num(info["layer_height"]))
    if info["raft_layers"]:
        text += ", raft %d layers (first %s mm)" % (info["raft_layers"], bb.num(info["first_layer_height"]))
    if info["flipped"]:
        text += ", turned over (plate top on the bed)"
    return text
