"""Artist retopo: the low-detail weights the rig takes by one call, Blender played by a few lines of Python."""
import sys
from types import ModuleType, SimpleNamespace

import numpy as np
from scipy.spatial import cKDTree

from hifipushie import artretopo_skin


class _Groups(list):
    """an object's vertex groups over its vertices' own lists of {group, weight}"""
    def __init__(self, verts):
        super().__init__(); self.verts = verts

    def new(self, name):
        k = len(self); vs = self.verts

        def remove(ids):
            for i in ids:
                vs[i].groups[:] = [g for g in vs[i].groups if g.group != k]

        def add(ids, w, _):
            remove(ids)
            for i in ids:
                vs[i].groups.append(SimpleNamespace(group=k, weight=w))
        self.append(SimpleNamespace(name=name, index=k, add=add, remove=remove)); return self[-1]

    def get(self, name):
        return next((g for g in self if g.name == name), None)

    def __contains__(self, name):
        return self.get(name) is not None

    def __getitem__(self, k):
        return self.get(k) if isinstance(k, str) else super().__getitem__(k)


class _P(np.ndarray):
    copy = lambda self: self + 0


class _Turn:
    inverted = to_3x3 = lambda self: self
    __matmul__ = lambda self, o: o


def _object(P, weights=None):
    vs = [SimpleNamespace(index=i, co=np.array(p, float).view(_P), normal=np.array([0, 0, 1.0]), groups=[]) for i, p in enumerate(P)]
    o = SimpleNamespace(data=SimpleNamespace(vertices=vs, polygons=[]), matrix_world=_Turn(), vertex_groups=_Groups(vs))
    for name in ("Jaw", "Head"):
        o.vertex_groups.new(name)
    for i, w in enumerate(weights or ()):
        o.vertex_groups["Jaw"].add([i], w, ""); o.vertex_groups["Head"].add([i], 1 - w, "")
    return o


class _KD:
    def __init__(self, n):
        self.P = []

    def insert(self, p, i):
        self.P.append(p)

    def balance(self):
        self.t = cKDTree(self.P)

    def find(self, p):
        d, i = self.t.query(p); return self.P[i], int(i), d


def test_the_rigs_low_detail_weights_put_each_lip_on_its_own_side(tmp_path, monkeypatch):
    """rig calls one function for them; without own_lip in it both lips of a shut mouth hang on the jaw"""
    mods = {n: ModuleType(n) for n in ("bpy", "mathutils", "mathutils.bvhtree", "mathutils.interpolate", "mathutils.kdtree", "blender_artretopo_common")}
    calls = []; mods["bpy"].data = SimpleNamespace(objects=SimpleNamespace(remove=lambda o: None))
    mods["bpy"].ops = SimpleNamespace(object=SimpleNamespace(data_transfer=lambda **k: calls.append(k["data_type"])))
    mods["mathutils.bvhtree"].BVHTree = SimpleNamespace(FromPolygons=lambda *a: SimpleNamespace(find_nearest_range=lambda *a: [])); mods["mathutils.interpolate"].poly_3d_calc = None
    mods["mathutils.kdtree"].KDTree = _KD; mods["blender_artretopo_common"].select_only = lambda *a, **k: None
    for n, m in {**mods, "artretopo_skin": artretopo_skin}.items():
        monkeypatch.setitem(sys.modules, n, m)
    monkeypatch.delitem(sys.modules, "hifipushie.blender_artretopo_lodweights", raising=False)
    from hifipushie import blender_artretopo_lodweights as LODW
    monkeypatch.delitem(sys.modules, "hifipushie.blender_artretopo_lodweights")
    x = np.arange(6) * 0.01; low = np.vstack([np.c_[x, 0 * x, 0 * x], np.c_[x, 0 * x, 0 * x + 1e-4]])              # the lower lip, and the upper on it
    fine = np.vstack([low, low + [0.005, 0, 0]]); jaw = [1.0] * 6 + [0.0] * 6; monkeypatch.setattr(LODW.C, "load_ply", lambda f, n: _object(low if "lod1" in f else fine), raising=False)
    for f in ("lod1.ply", "low.ply"):
        (tmp_path / f).write_text("")
    body, lo = _object(fine, jaw * 2), _object(low, [1.0] * 12)                                               # the nearest face gave both lips the lower one's
    LODW.from_body(lo, body, str(tmp_path), "Jaw"); assert calls == ["VGROUP_WEIGHTS"]
    assert [sum(g.weight for g in v.groups if g.group == 0) for v in lo.data.vertices] == jaw
