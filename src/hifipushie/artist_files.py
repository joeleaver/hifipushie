"""Files in and out of a session: library versions downloaded for a tool, and what a tool wrote sent back as the task's files.

A version reaches a tool two ways: in a parameter of its own (artist_caps.Policy.inputs), or anywhere inside the arguments as
{"$input": "ref_<n>"}, which is what the department makes of a caller's {"$version": "<id>[/<role>]"} (contract 10.1)."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from fnmatch import fnmatch
from pathlib import Path


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-]", "_", s)


def _error(message: str, retryable: bool = False) -> dict:
    return {"status": "error", "content": [], "error": {"message": message, "retryable": retryable}}



def _questions(text: str):
    """Questions for the designer (terrain tools return them as JSON, possibly after a "saved ..." line)."""
    if "questions for the designer" not in text:
        return None
    i = text.find("{")
    while i >= 0:
        try:
            d = json.loads(text[i:])
        except ValueError:
            i = text.find("{", i + 1)
            continue
        if isinstance(d, dict) and d.get("status") == "questions for the designer":
            return d.get("questions") or []
        return None
    return None


MAPS = ("basecolor", "normal", "roughness", "metallic", "specular_gltf", "specular", "ao", "orm", "height")
MIMES = {".glb": "model/gltf-binary", ".gltf": "model/gltf+json", ".fbx": "application/octet-stream",
         ".obj": "model/obj", ".json": "application/json", ".png": "image/png", ".npy": "application/octet-stream",
         ".raw": "application/octet-stream", ".csv": "text/csv", ".bin": "application/octet-stream",
         ".jpg": "image/jpeg", ".exr": "image/x-exr"}


def _mime(p: Path) -> str:
    return MIMES.get(p.suffix.lower(), "application/octet-stream")


def _role(p: Path, name: str) -> str:
    ext = p.suffix.lower().lstrip(".")
    if ext == "png":
        for m in MAPS:
            if p.stem.endswith("_" + m) or p.stem == m:
                return m
        return "png"
    return ext or "file"


def _stamps(d: Path) -> dict:
    """{file: (mtime_ns, size)} under d: what a call wrote there is what differs afterwards."""
    if not d.is_dir():
        return {}
    return {p: (st.st_mtime_ns, st.st_size) for p in d.rglob("*") if p.is_file() for st in [p.stat()]}


class Files:
    """the Runner's part that moves files (it has the session, the department and the runner's id)"""

    def _fetch_input(self, task: dict, arg: str) -> Path:
        inp = (task.get("inputs") or {}).get(arg)
        if not inp:
            raise ValueError(f"no input for {arg!r} (a library version id)")
        data = self.dept.get_bytes(inp["url"])
        sha = hashlib.sha256(data).hexdigest()
        if inp.get("sha256") and sha != inp["sha256"]:
            raise ValueError(f"input {arg}: sha256 mismatch ({sha} != {inp['sha256']})")
        fname = Path(inp.get("filename") or arg).name
        fname = re.sub(r"[^A-Za-z0-9_.\-]", "_", fname) or arg
        d = self.session.ws / "_artist" / "inputs"
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{sha[:16]}_{fname}"
        p.write_bytes(data)
        return p

    def put_blob(self, data: bytes, mime: str) -> str:
        sha = hashlib.sha256(data).hexdigest()
        if sha not in self.uploaded:
            self.dept.request("PUT", f"/v1/runners/{self.runner_id}/blobs/{sha}", raw=data, ctype=mime,
                              timeout=600)
            self.uploaded.add(sha)
        return sha

    def _content(self, items: list[dict]) -> tuple[list[dict], list | None]:
        out, questions = [], None
        for it in items:
            if it["type"] == "image":
                sha = self.put_blob(Path(it["path"]).read_bytes(), it["mime"])
                out.append({"type": "image", "blob": sha, "mime": it["mime"]})
            else:  # the session's scratch paths in a tool's text say nothing useful off this machine
                text = it["text"].replace(str(self.session.ws / "_artist" / "out"), "<scratch>")
                out.append({"type": "text", "text": text.replace(str(self.session.ws), "<workspace>")})
                q = _questions(it["text"])
                if q is not None:
                    questions = q
        return out, questions

    def _refs(self, task: dict, args):
        """the arguments with every {"$input": key} replaced by the path of that input, downloaded"""
        if isinstance(args, list):
            return [self._refs(task, a) for a in args]
        if not isinstance(args, dict):
            return args
        if "$input" not in args:
            return {k: self._refs(task, v) for k, v in args.items()}
        if args.get("as") == "json":    # (the department swaps these for the file's content before it hands the task out)
            raise ValueError(f"the department could not read {args['$input']} as JSON")
        return str(self._fetch_input(task, args["$input"]))

    def _files(self, d: Path, unchanged: dict | None = None, keep: tuple = ()) -> list[dict]:
        """Every file under d as a task file (blobs uploaded), but those still as they were in `unchanged`; with `keep`,
        only files of those names, by their name alone."""
        files = []
        now = _stamps(d)
        for p in sorted(now):
            if unchanged is not None and unchanged.get(p) == now[p] or keep and not any(fnmatch(p.name, k) for k in keep):
                continue
            mime = _mime(p)
            files.append({"role": _role(p, self.session.name), "filename": p.name if keep else str(p.relative_to(d)),
                          "blob": self.put_blob(p.read_bytes(), mime), "mime": mime})
        return files

    def _spec_path(self) -> Path:
        s = self.session
        return (s.ws / "terrain" / s.name if s.kind == "terrain" else s.ws / s.name) / "spec.json"

    def _spec_file(self) -> dict:
        p = self._spec_path()
        if not p.exists():
            raise ValueError(f"{self.session.name} has no spec yet")
        return {"role": "spec", "filename": "spec.json", "blob": self.put_blob(p.read_bytes(), "application/json"),
                "mime": "application/json"}

    def _spec_files(self) -> list[dict]:
        """What an export's files carry of their source: the subject's spec (role "spec": what the next session
        hydrates from) when it has one, and a plant's / stand's own definition of that name (role "plant_spec" /
        "stand_spec": kept beside its export; not a model spec, so never hydrated as one). An export of a plant or
        a stand has no model spec, and asking for one failed the whole export."""
        s = self.session
        out = [self._spec_file()] if self._spec_path().exists() else []
        for role, p in (("plant_spec", s.ws / "plants" / s.name / "plant.json"),
                        ("stand_spec", s.ws / "stands" / s.name / "stand.json")):
            if s.kind == "model" and p.is_file():
                out.append({"role": role, "filename": f"{role}.json",
                            "blob": self.put_blob(p.read_bytes(), "application/json"), "mime": "application/json"})
        return out

    def _snapshot(self, task: dict, look: bool) -> dict:
        s = self.session
        if not self._spec_path().exists():
            return _error(f"nothing to snapshot: {s.kind} {s.name} has no spec yet")
        spec_file = self._spec_file()
        content = [{"type": "text", "text": f"snapshot of {s.kind} {s.name}"}]
        if look:
            out = s.ws / "_artist" / "out" / _safe(task["task_id"])
            shutil.rmtree(out, ignore_errors=True)
            if s.kind == "terrain":
                req = {"op": "call", "tool": "look_terrain", "args": {"name": s.name, "map": True, "size": 800}}
            else:
                req = {"op": "call", "tool": "look",
                       "args": {"name": s.name, "paint": False, "size": 384, "resolution": 128}}
            rep = self._call(task, {**req, "out": str(out / "content")})
            if rep.get("ok"):
                imgs, _ = self._content([c for c in rep["content"] if c["type"] == "image"])
                content += imgs
                # the look also as a file (role "preview"): a snapshot published to the library then carries its
                # image, so a sculpt WIP shows in dailies and gets reviewed on it (it reached dailies spec-only)
                files = [{"role": "preview", "filename": f"preview{i or ''}.{'png' if im['mime'] == 'image/png' else 'jpg'}",
                          "blob": im["blob"], "mime": im["mime"]} for i, im in enumerate(imgs)]
                return {"status": "ok", "content": content, "files": [spec_file] + files}
            content.append({"type": "text", "text": f"(no look: {rep.get('error')})"})
        return {"status": "ok", "content": content, "files": [spec_file]}
