"""Artist retopo: a rigged glb whose bones rest unturned, as a game's own clips need them (plain Python + numpy, no Blender).

Blender lays a bone along its length and writes that turn into the file, so the joints of what it exports rest turned; a clip
made for the skeleton as it was given (every joint at its point, no turn: a keyed turn is the pose's own) would twist the body. The
weights and the shape do not depend on it: a joint's turn at rest cancels against its inverse bind matrix. So `rewrite` gives every
joint its place alone, writes the inverse bind matrices to match, puts back what rides a bone rigidly, and takes out the armature's own
node, which holds nothing. turn: the whole thing half round, to face -z where glTF's front is +z (what was modelled for such a game)."""
from __future__ import annotations

import json
import struct
from pathlib import Path

import numpy as np

HALF = np.diag([-1.0, 1.0, -1.0, 1.0])


def read(path) -> tuple[dict, bytearray]:
    b = Path(path).read_bytes()
    if b[:4] != b"glTF":
        raise ValueError(f"{Path(path).name} is not a .glb file")
    at, J, B = 12, None, bytearray()
    while at + 8 <= len(b):
        n, kind = struct.unpack_from("<II", b, at); body = b[at + 8:at + 8 + n]; at += 8 + n
        if kind == 0x4E4F534A:
            J = json.loads(body)
        elif kind == 0x004E4942:
            B = bytearray(body)
    return J, B


def write(path, J: dict, B: bytes):
    j = json.dumps(J, separators=(",", ":")).encode(); j += b" " * (-len(j) % 4); B = bytes(B) + b"\0" * (-len(B) % 4)
    Path(path).write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(j) + len(B)) + struct.pack("<II", len(j), 0x4E4F534A) + j + struct.pack("<II", len(B), 0x004E4942) + B)


_KIND = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}
_WIDE = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def table(J, B, i) -> np.ndarray:
    """an accessor's numbers as a writable view into B"""
    a = J["accessors"][i]; v = J["bufferViews"][a["bufferView"]]; t = np.dtype(_KIND[a["componentType"]]); w = _WIDE[a["type"]]
    if "sparse" in a or a["componentType"] not in _KIND:
        raise ValueError("a sparse accessor, or one of small signed numbers: export the file again without them")
    return np.ndarray((a["count"], w), t, B, v.get("byteOffset", 0) + a.get("byteOffset", 0), (v.get("byteStride") or w * t.itemsize, t.itemsize))


def local(n) -> np.ndarray:
    if "matrix" in n:
        return np.array(n["matrix"], float).reshape(4, 4).T
    x, y, z, w = n.get("rotation", (0, 0, 0, 1)); M = np.eye(4)
    M[:3, :3] = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]) * np.array(n.get("scale", (1, 1, 1)))
    M[:3, 3] = n.get("translation", (0, 0, 0)); return M


def worlds(J) -> list:
    N = J["nodes"]; out = [None] * len(N); up = {c: i for i, n in enumerate(N) for c in n.get("children", [])}

    def at(i):
        if out[i] is None:
            out[i] = at(up[i]) @ local(N[i]) if i in up else local(N[i])
        return out[i]
    return [at(i) for i in range(len(N))]


def _put(n, M):
    """a node's place as a matrix, or as a move alone where it is one"""
    for k in ("matrix", "translation", "rotation", "scale"):
        n.pop(k, None)
    if np.allclose(M[:3, :3], np.eye(3), atol=1e-9):
        if np.abs(M[:3, 3]).max() > 0:
            n["translation"] = [float(x) for x in M[:3, 3]]
    else:
        n["matrix"] = [float(x) for x in M.T.ravel()]


def _without(J, gone: int):
    """a node taken out, its children in its place"""
    N = J["nodes"]; kids = N[gone].get("children", [])
    spread = lambda L: [c for i in L for c in (kids if i == gone else [i])]
    for s in J["scenes"]:
        s["nodes"] = spread(s.get("nodes", []))
    for n in N:
        if "children" in n:
            n["children"] = spread(n["children"])
    N.pop(gone); new = lambda i: i - (i > gone)
    for s in J["scenes"]:
        s["nodes"] = [new(i) for i in s["nodes"]]
    for n in N:
        if "children" in n:
            n["children"] = [new(i) for i in n["children"]]
    for s in J.get("skins", []):
        s["joints"] = [new(i) for i in s["joints"]]
        if s.get("skeleton") == gone:
            s.pop("skeleton")
        elif "skeleton" in s:
            s["skeleton"] = new(s["skeleton"])


def _half_turn(J, B, k: int):
    """an accessor's points or directions half round about y, in place: x and z change sign; one kept sparse (Blender writes shape keys so) in
    what it does hold"""
    a = J["accessors"][k]; parts = [{q: v for q, v in a.items() if q != "sparse"}] if "bufferView" in a else []
    if "sparse" in a:
        parts.append({**a["sparse"]["values"], "count": a["sparse"]["count"], "componentType": a["componentType"], "type": a["type"]})
    for part in parts:
        v = table({**J, "accessors": [part]}, B, 0); v[:, 0] *= -1; v[:, 2] *= -1
    if "min" in a and "max" in a:
        lo, hi = a["min"], a["max"]; a["min"], a["max"] = [-hi[0], lo[1], -hi[2], *lo[3:]], [-lo[0], hi[1], -lo[2], *hi[3:]]


def rewrite(path, bones, turn: bool = False) -> dict:
    """the file at `path` with its joints unturned at the given places. bones: artretopo_skeleton's (name, parent, head; z up, facing -y).
    Refused when the file's joints are not those bones"""
    J, B = read(path); N = J["nodes"]; old = worlds(J); T = HALF if turn else np.eye(4)
    if J.get("animations") or not J.get("skins"):
        raise ValueError(f"{Path(path).name}: a skinned file without clips is needed")
    joints = {N[i]["name"]: i for s in J["skins"] for i in s["joints"]}; want = {b["name"]: b for b in bones}
    if set(joints) != set(want):
        raise ValueError(f"{Path(path).name}: its joints are not the skeleton's: {sorted(set(joints) ^ set(want))[:6]}")
    up = {c: i for i, n in enumerate(N) for c in n.get("children", [])}; place = {}
    for n, b in want.items():
        x, y, z = b["head"]; M = np.eye(4); M[:3, 3] = (T @ [x, z, -y, 1])[:3]; place[joints[n]] = M
        if b["parent"] and up.get(joints[n]) != joints[b["parent"]]:
            raise ValueError(f"{Path(path).name}: {n} does not hang from {b['parent']}")
        if np.abs((T @ old[joints[n]])[:3, 3] - M[:3, 3]).max() > 1e-3:
            raise ValueError(f"{Path(path).name}: {n} is not where the skeleton has it")
    skinned = {i for i, n in enumerate(N) if "skin" in n}; new = [place.get(i) if i in place else T @ old[i] for i in range(len(N))]
    for i in skinned:                                   # a skinned mesh's own node counts for nothing in glTF: its vertices are turned
        new[i] = np.eye(4)
    turned = set()
    if turn:
        for i in skinned:
            for p in J["meshes"][N[i]["mesh"]]["primitives"]:
                for a in (p["attributes"], *p.get("targets", [])):          # (a shape key's numbers are moves: they turn the same)
                    for k in {a[q] for q in ("POSITION", "NORMAL", "TANGENT") if q in a} - turned:
                        turned.add(k); _half_turn(J, B, k)
    root = next(joints[n] for n, b in want.items() if not b["parent"]); arm = up.get(root)
    if arm is not None:                                 # the armature's own node: its place goes into its children
        new[arm] = np.eye(4)
    for i, n in enumerate(N):
        _put(n, np.linalg.inv(new[up[i]]) @ new[i] if i in up else new[i])
    done = set()
    for s in J["skins"]:
        if s["inverseBindMatrices"] in done:
            continue
        done.add(s["inverseBindMatrices"]); v = table(J, B, s["inverseBindMatrices"])
        for r, i in zip(v, s["joints"]):
            r[:] = np.linalg.inv(new[i]).T.ravel()
    renamed = {}
    for i, n in enumerate(N):                           # a clip finds its bones by name: only the bone may have it
        if i not in place and n.get("name") in want:
            free = next(f"{n['name']}_{w}" for w in ("mesh", *range(1, 99)) if f"{n['name']}_{w}" not in want); renamed[n["name"]] = free; n["name"] = free
    if arm is not None:
        _without(J, arm)
    write(path, J, B)
    return {"joints": len(want), "faces": "-z" if turn else "+z", **({"renamed": renamed} if renamed else {})}
