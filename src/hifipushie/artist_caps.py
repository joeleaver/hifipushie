"""What the department is offered: the live tool registry as artist/1 capabilities, through one policy table (POLICY).

Files never come or go as host paths: a parameter that names one is dropped, or takes a library version (`inputs`; the department resolves
"<version id>" or "<version id>/<role>" and the runner downloads it: artist_files), and what a tool writes comes back as task files."""
from __future__ import annotations

import asyncio
import copy
import re
from dataclasses import dataclass, field

FAST = {"guide", "kit_reference", "heavy_queue", "get_model", "put_model", "edit_model", "history", "revert", "measure",
        "clearance", "set_reference", "set_plan", "check",
        "look"}  # ~10 s at the default resolution: worth waiting for inline (a big close-up becomes a task to poll)
SLOW = {  # (documentation: anything not fast or very_slow is slow, new tools included)
    "compare", "fit", "rig", "style_check", "sync", "set_terrain", "check_terrain", "export", "snapshot"}
VERY_SLOW = {"export_asset", "look_terrain", "export_terrain", "export_plant", "export_stand", "clutter_kit"}
MUTATES = {"put_model", "edit_model", "revert", "set_plan", "fit", "set_reference", "set_terrain", "sync",
           "terrain_history"}  # terrain_history: only with revert_to, but it can
BLENDER = {"look", "rig", "style_check", "sync", "export_asset", "look_terrain", "export_terrain", "snapshot"}
NO_BLENDER = FAST | {"compare", "fit", "set_terrain", "check_terrain", "export", "terrain_history"}
IMAGES = {"retopo_start", "retopo_look", "retopo_slices", "retopo_cage", "retopo_press", "retopo_compare", "retopo_armature", "retopo_rom", "retopo_lod",
          "look", "set_reference", "compare", "fit", "set_plan", "check", "rig", "export_asset", "look_terrain",
          "snapshot", "make_clutter", "look_clutter"}
FILES = {"retopo_report", "export", "export_asset", "export_terrain", "snapshot", "export_plant", "export_stand", "make_clutter",
         "clutter_kit"}
PAINTED = {"look", "style_check"}  # render the Blender scene in EEVEE by default (painted looks; style colours)

# Left out of the department: they list or reach the host (every model on this machine; the person's Blender).
EXCLUDE = {"list_models": "lists every model on this machine, not the session's subject",
           "pull": "takes edits back from a person's Blender on this machine (a standalone feature)",
           "find_tool": "the runner offers every tool directly",
           "call_tool": "the runner offers every tool directly"}
# Tools that take no subject are only offered when known to be harmless (an unknown one might list the host).
SUBJECTLESS_OK = {"guide", "kit_reference", "heavy_queue",  # heavy_queue: no paths, pids or dirs (resources_queue.queue_view)
                  "make_clutter", "clutter_kit", "look_clutter"}  # generators: their folders are confined (POLICY)

# Host-path parameters: dropped from the schema. Their values are set by the runner (outputs into the task's
# scratch dir) or not at all. Unknown tools: any string parameter with a path-like name is dropped too.
HOST_PATH_NAMES = {"save", "path", "out_dir", "out", "dir", "file", "filepath", "image_path"}
# An output-directory parameter the runner drops is FILLED with the task's files dir (unless the policy says how), so
# whatever a tool exports comes back as task files. Left unfilled, the tool wrote to its default folder in the
# session workspace and the result had `files: []` (export_plant / export_stand, 2026-11-15).
OUT_DIR_NAMES = {"out_dir"}

IMAGE_INPUT = {"type": "string", "x-oxidegen": "version", "description": "a library version id (an image)"}
SCULPT_INPUT = {"type": "string", "x-oxidegen": "version", "description": "the fused sculpt: \"<library version id>/mesh_ply\" (make_point_cloud's "
                "PLY; an id alone takes the version's first file)"}
GLB_INPUT = {"type": "string", "x-oxidegen": "version", "description": "a finished character: \"<library version id>/glb\" (an id alone takes the "
             "version's first file)"}
MESH_NAME = r"[^/\\:.\x00-\x1f][^/\\:\x00-\x1f]*"  # a mesh of the retopo by name (high, low, final.glb): a path would read this computer's files


@dataclass
class Policy:
    drop: tuple = ()                     # parameters removed (the runner fills the required ones)
    fill: dict = field(default_factory=dict)  # parameter -> how the runner fills it: "obj", "dir"
    inputs: dict = field(default_factory=dict)  # new parameter -> (tool parameter it becomes, schema)
    restrict: dict = field(default_factory=dict)  # parameter -> regex its string value must match
    # files the tool writes under this workspace folder during the call come back as task files (named relative to
    # it): for tools that write into a lasting folder of the session (make_clutter's <ws>/clutter/<style>_<kind>/)
    collect: str | None = None
    keep: tuple = ()                     # of what it collects: only files with these names (fnmatch), sent back without their folders
    # parameter (a name or a list of names) -> workspace folder: each name must be a safe folder name, existing there,
    # and becomes that folder's path (look_clutter's `folders`: what make_clutter / clutter_kit made in this session)
    under: dict = field(default_factory=dict)


POLICY = {
    "look": Policy(drop=("save",), restrict={"matcap": r"[A-Za-z0-9_.\-]+"}),  # a "/" loads any host file
    "set_plan": Policy(drop=("save",)),
    "check": Policy(drop=("save",)),
    "rig": Policy(drop=("save",)),
    "style_check": Policy(drop=("save",)),
    "set_reference": Policy(drop=("image_path",), inputs={"image": ("image_path", IMAGE_INPUT)}),
    "export": Policy(drop=("path",), fill={"path": "obj"}),
    "export_asset": Policy(drop=("out_dir", "save"), fill={"out_dir": "dir"}),
    "export_terrain": Policy(drop=("out_dir",), fill={"out_dir": "dir"}),
    "export_plant": Policy(drop=("out_dir",), fill={"out_dir": "dir"}),
    "export_stand": Policy(drop=("out_dir",), fill={"out_dir": "dir"}),
    # clutter: folders live in <ws>/clutter (the tool's own default), so look_clutter can show them by name
    "make_clutter": Policy(drop=("out_dir",), collect="clutter"),
    "clutter_kit": Policy(drop=("out_dir",), fill={"out_dir": "ws:clutter"}, collect="clutter"),
    "look_clutter": Policy(drop=("save",), fill={"save": "png"}, under={"folders": "clutter"}),
    # artist retopo: works in <ws>/retopo/<name>/<sculpt>, which goes when the session closes: the steps whose
    # product a person would go on from send it back (not clean, repose, primitives, bake and fill, whose files only the next step reads)
    "retopo_start": Policy(inputs={"mesh": ("mesh", SCULPT_INPUT), "concept": ("concept", IMAGE_INPUT)}),
    "retopo_look": Policy(restrict={"mesh": MESH_NAME, "over": MESH_NAME}),
    "retopo_slices": Policy(restrict={"mesh": MESH_NAME}),
    "retopo_measure": Policy(restrict={"mesh": MESH_NAME}),
    "retopo_compare": Policy(restrict={"result": MESH_NAME}),
    "retopo_cage": Policy(collect="retopo", keep=("cage_v*.py", "part_*_cage_v*.py")),
    "retopo_press": Policy(collect="retopo", keep=("low.ply", "lod1.ply", "part_*_low.ply")),
    "retopo_assemble": Policy(collect="retopo", keep=("final.glb",)),
    "retopo_armature": Policy(collect="retopo", keep=("rigged.glb", "rig.json"), inputs={"mesh": ("mesh", GLB_INPUT)}),
    "retopo_rom": Policy(collect="retopo", keep=("rom.json", "rom_final.txt")),
    "retopo_lod": Policy(collect="retopo", keep=("lod1_rigged.glb",)),
    "retopo_report": Policy(fill={"out_dir": "dir"}),
}
SAFE_FOLDER = r"[A-Za-z0-9][A-Za-z0-9_\-]{0,80}"
UNDER_NOTE = ("names of folders this session made (as make_clutter / clutter_kit report them, e.g. real_boulder); "
              "not paths")


def fills(name: str, dropped) -> dict:
    """How the runner fills a tool's dropped parameters: the policy's, plus the task's files dir for a dropped
    output directory (OUT_DIR_NAMES) the policy doesn't handle (no fill, no collect)."""
    pol = POLICY.get(name, Policy())
    f = dict(pol.fill)
    if pol.collect is None:
        for p in dropped:
            if p in OUT_DIR_NAMES and p not in f:
                f[p] = "dir"
    return f


FILLS: dict[str, dict] = {}  # tool -> fills(), recorded by capability() (the runner fills only what the tool takes)


def subject_kinds(tool: str, takes_name: bool) -> list[str]:
    if not takes_name:
        return ["model", "terrain"]
    return ["terrain"] if "terrain" in tool else ["model"]


def _is_string(schema: dict) -> bool:
    if schema.get("type") == "string":
        return True
    return any(s.get("type") == "string" for s in schema.get("anyOf", []) if isinstance(s, dict))


def _host_path_param(pname: str, schema: dict) -> bool:
    return _is_string(schema) and (pname in HOST_PATH_NAMES or pname.endswith(("_path", "_dir", "_file")))


def _title(desc: str) -> str:
    """The description's first sentence (or clause), as a short title."""
    first = re.split(r"(?<=[a-z)])[.:;] ", " ".join(desc.split()), maxsplit=1)[0].rstrip(".")
    return first if len(first) <= 80 else first[:77].rsplit(" ", 1)[0] + "..."


def capability(tool) -> tuple[dict | None, str]:
    """One tool of the registry as an artist/1 Capability (None and why, when it's left out)."""
    name = tool.name
    if name in EXCLUDE:
        return None, EXCLUDE[name]
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,40}", name):
        return None, "not a valid capability name"
    schema = copy.deepcopy(tool.input_schema or {"type": "object", "properties": {}})
    props = schema.setdefault("properties", {})
    required = list(schema.get("required") or [])
    takes_name = "name" in props
    if not takes_name and name not in SUBJECTLESS_OK:
        return None, "takes no subject and isn't known to be harmless"
    pol = POLICY.get(name, Policy())
    drop = set(pol.drop) | {p for p, s in props.items() if p != "name" and _host_path_param(p, s)}
    fill = fills(name, drop & set(props))
    for p in sorted(drop):
        if p in required and p not in fill and p not in {v[0] for v in pol.inputs.values()}:
            return None, f"needs a host path ({p}) the runner doesn't know how to fill"
    for p in drop | {"name"}:
        props.pop(p, None)
    required = [r for r in required if r not in drop and r != "name"]
    for new, (param, sch) in pol.inputs.items():
        optional = param == new and param in props and param not in required      # (the tool's own parameter, and it can go without)
        props[new] = dict(sch)
        if not optional and new not in required:
            required.append(new)
    for p, rx in pol.restrict.items():
        if p in props:
            props[p]["pattern"] = f"^{rx}$"
    for p in pol.under:
        if p in props:
            sch = props[p]
            target = sch.get("items") if sch.get("type") == "array" and isinstance(sch.get("items"), dict) else sch
            target["pattern"] = f"^{SAFE_FOLDER}$"
            sch["description"] = UNDER_NOTE
    FILLS[name] = fill
    schema["required"] = required
    if not required:
        schema.pop("required")
    schema.pop("title", None)
    desc = tool.description or ""
    timing = "fast" if name in FAST else "very_slow" if name in VERY_SLOW else "slow"
    returns = ["text"] + (["image"] if name in IMAGES else []) + (["file"] if name in FILES or pol.keep else [])
    return {
        "tool": name,
        "title": tool.title or _title(desc) or name,
        "description": desc,
        "input_schema": schema,
        "returns": returns,
        "publishes": False,
        "timing": timing,
        "mutates_subject": name in MUTATES,
        # painted looks render in EEVEE, which wants a GPU-capable context: on a local runner Blender finds one;
        # the department-facing flag stays false (a hosted sculpt-cpu box would need the split, contract §7)
        "needs": {"gpu": False, "blender": name in BLENDER or name not in NO_BLENDER},
        "subject_kinds": subject_kinds(name, takes_name),
    }, ""


SNAPSHOT = {
    "tool": "snapshot",
    "title": "Snapshot the subject",
    "description": ("The subject's current spec as a file (role \"spec\", spec.json) plus a quick look (a clay contact "
                    "sheet for a model, the map for a terrain), also filed as role \"preview\" (preview.png), so a "
                    "working state published to the library shows (and is reviewed) by its image. look=false skips "
                    "the image."),
    "input_schema": {"type": "object", "properties": {
        "look": {"type": "boolean", "default": True, "description": "include a quick look image"}}},
    "returns": ["text", "image", "file"],
    "publishes": False,
    "timing": "slow",
    "mutates_subject": False,
    "needs": {"gpu": False, "blender": True},
    "subject_kinds": ["model", "terrain"],
}


def capabilities(preload: list[str] = ()) -> tuple[list[dict], dict]:
    """(capabilities, {left-out tool: why}) from the live registry, plus the adapter's own `snapshot`."""
    import importlib
    for mod in preload:
        importlib.import_module(mod)
    from .server import enable_all, mcp
    enable_all()  # every tool native: a department session gets every capability
    caps, left = [], {}
    for t in asyncio.run(mcp.list_tools()):
        cap, why = capability(t)
        if cap:
            caps.append(cap)
        else:
            left[t.name] = why
    caps.append(copy.deepcopy(SNAPSHOT))
    return caps, left


def instructions() -> str:
    from .server import INSTRUCTIONS
    return (INSTRUCTIONS + "\nAs the department's sculpt artist: a session works on ONE subject (a model or a terrain), so "
            "tools take no `name`. Every tool is offered directly here (no find_tool / call_tool). Files never come as host paths: set_reference takes `image`, a library version id; retopo_start takes `mesh` as \"<version id>/mesh_ply\" and `concept`, retopo_armature `mesh` as \"<version id>/glb\"; any other argument that wants a file takes {\"$version\": \"<version id>[/<role>]\"}. "
            "exports come back as task files (glb, fbx, obj, maps, json, and the spec): export_asset, export_terrain, "
            "export_plant and export_stand (name the plant or stand as the session's model; its plant.json / "
            "stand.json comes back as role plant_spec / stand_spec), make_clutter and clutter_kit (each kind "
            "a folder such as real_boulder; look_clutter takes those folder names, made in the same session). `snapshot` "
            "returns the spec and a quick look, to publish a working state. A session's workspace is gone when it "
            "closes: publish what you want to keep.")
