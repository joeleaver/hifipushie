"""What the disk policy (disk.py) may never delete, whatever its age or budget.

- A model named in approved.json, its stages, and any path named there.
- specs, history, references: KEEP_NAMES / KEEP_SUFFIXES, in any folder, and everything that is not a regular file.
- scene.blend (and any .blend) outside a stage whose writer still exists: the old garment routes are gone and a
  person may have edited it (docs/notes/codified.md). disk.py's entries never list one.
- Anything a symlink resolves to or into (other homes share this one's caches by links), and everything under a link's
  target when the target is a folder. Links are looked for in the home, the data root and the checkouts.
- Files a live process has open, mapped, or names on its command line; a folder that is its working directory.
- Names (image ids, map files, job folders) any spec, history entry, note, script or saved .blend mentions.

Anything unreadable on the way (approved.json, a link root) refuses the sweep: not knowing is not a permission."""

from __future__ import annotations

import gzip
import io
import json
import os
import re
import subprocess
from pathlib import Path

KEEP_NAMES = {"spec.json", "approved.json", "approved.yaml", "human_refs.json", "blockin_rows.json"}
KEEP_DIRS = {"history", "refs", "_templates", "assets"}
KEEP_SUFFIXES = {".blend", ".pt", ".pt2", ".onnx", ".task", ".safetensors", ".ckpt", ".pth"}  # (scenes, weights)
TEXT = {".json", ".md", ".txt", ".py", ".toml", ".yaml", ".yml", ".sh", ".log", ".html", ".mjs", ".csv", ".jsonl"}
TOKEN = re.compile(rb"job_[0-9a-f]{8,}|mk_[a-z]+_[0-9a-f]{8,}|(?<![0-9a-f])[0-9a-f]{16}(?![0-9a-f])")
BLEND_TOKEN = re.compile(rb"_images[/\\]([\w.\-]{1,160})")
SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", "target"}


SELF = ("_cache/cloth", "_images", "_disk")  # (job folders and map sidecars naming themselves, and the lists of what to delete)
DATA = Path("/mnt/data/hifipushie")


class Refused(Exception):
    """The sweep cannot tell what is protected, so it deletes nothing."""


def kept(path) -> bool:
    """True for a file the policy never deletes by its name alone (specs, history, references, scenes, weights).
    `path`: inside the home or the entry, so that a home lying under a folder called refs is not all kept."""
    p = Path(path)
    return p.name in KEEP_NAMES or p.suffix in KEEP_SUFFIXES or bool(KEEP_DIRS & set(p.parts))


def data_root() -> Path:
    return Path(os.environ.get("HIFIPUSHIE_DATA") or DATA)


def checkouts() -> list:
    """The repo's main checkout and worktrees (their docs, examples and scripts name models and images)."""
    here = Path(__file__).resolve().parent.parent.parent
    main = here
    git = here / ".git"
    if git.is_file():  # (a worktree: .git is a file naming <main>/.git/worktrees/<name>)
        m = re.match(r"gitdir: (.*)/\.git/worktrees/", git.read_text())
        main = Path(m[1]) if m else here
    out = [main]
    wt = main / ".git" / "worktrees"
    if wt.is_dir():
        for d in wt.iterdir():
            f = d / "gitdir"
            if f.exists() and Path(f.read_text().strip()).parent.is_dir():
                out.append(Path(f.read_text().strip()).parent)
    return out


def roots(home: Path) -> list:
    """Where links and references to this home are looked for: the home, the data root, the checkouts.
    Never fewer: no setting takes a root away, it would take what its links and notes protect."""
    out = []
    for r in [home, data_root(), DATA, *checkouts()]:
        r = Path(os.path.realpath(r))
        if r.is_dir() and not any(r == o or o in r.parents for o in out):
            out = [o for o in out if r not in o.parents] + [r]
    return out


def walk(root, files: bool = True):
    """(entry, is_link) of everything under root, not following links, the vendored trees skipped."""
    stack = [str(root)]
    while stack:
        top = stack.pop()
        try:
            it = list(os.scandir(top))
        except FileNotFoundError:
            continue
        except PermissionError as e:
            raise Refused(f"unreadable folder {e.filename}: cannot tell what links or names the caches") from e
        for e in it:
            if e.is_symlink():
                yield e, True
            elif e.is_dir(follow_symlinks=False):
                if e.name not in SKIP_DIRS:
                    stack.append(e.path)
            elif files:
                yield e, False


def links(home: Path) -> dict:
    """{real target: one link naming it} of every symlink in the roots that resolves into the home. Links inside
    the home count: they say something still points there."""
    home = os.path.realpath(home)
    out = {}
    for r in roots(Path(home)):
        for e, is_link in walk(r, files=False):
            if not is_link:
                continue
            t = os.path.realpath(e.path)
            if t == home or not (t.startswith(home + "/") or home.startswith(t.rstrip("/") + "/")):
                continue  # (a link to the whole home is the same home under another name)
            if t.startswith(home + "/"):
                out.setdefault(t, e.path)
    return out


def approved(home: Path) -> set:
    """Every string in approved.json's entries: model names and paths ($HIFIPUSHIE_APPROVED, else the home's)."""
    out: set = set()
    for f in {Path(home) / "approved.json", Path(os.environ.get("HIFIPUSHIE_APPROVED") or Path(home) / "approved.json")}:
        if not f.exists():
            continue
        try:
            d = json.loads(f.read_text())
            stack = [d["approved"]]
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise Refused(f"{f} is unreadable ({e}): nothing is deleted until it reads") from e
        while stack:
            v = stack.pop()
            if isinstance(v, dict):
                stack += list(v.values())
            elif isinstance(v, list):
                stack += v
            elif isinstance(v, str):
                out.add(v)
    return out


def open_paths() -> set:
    """Real paths live processes have open, mapped, as their cwd, or name on their command lines."""
    out: set = set()
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            out.add(os.readlink(p / "cwd"))
            for f in os.listdir(p / "fd"):
                out.add(os.readlink(p / "fd" / f))
            for ln in (p / "maps").read_text(errors="replace").splitlines():
                i = ln.find("/")
                if i > 0:
                    out.add(ln[i:])
            for a in (p / "cmdline").read_bytes().split(b"\0"):
                if a[:1] == b"/":
                    out.add(os.path.realpath(os.fsdecode(a)))
        except OSError:
            continue
    out.discard("/")
    return out


def _blend_names(path: str) -> set:
    """Image file names a saved scene loads from an _images store (Blender saves our scenes uncompressed)."""
    out, tail = set(), b""
    with open(path, "rb") as f:
        magic = f.read(7)
    if magic == b"BLENDER":
        f = open(path, "rb")
    elif magic[:2] == b"\x1f\x8b":
        f = gzip.open(path, "rb")
    elif magic[:4] == b"\x28\xb5\x2f\xfd":  # (zstd: what Blender itself writes when asked to compress)
        try:
            p = subprocess.run(["zstd", "-dcq", path], capture_output=True, check=True)
        except (OSError, subprocess.CalledProcessError) as e:
            raise Refused(f"{path}: a compressed .blend, and zstd could not read which images it loads ({e})") from e
        f = io.BytesIO(p.stdout)
    else:  # (empty, cut short or not a scene: it loads nothing)
        return out
    with f:
        while True:
            b = f.read(1 << 24)
            if not b:
                return out
            buf = tail + b
            out |= {os.fsdecode(m) for m in BLEND_TOKEN.findall(buf)}
            tail = buf[-256:]


def references(home: Path, skip=frozenset()) -> set:
    """Every id, map name and job folder that a spec, history entry, json, note, script or saved .blend in the roots
    mentions: bytes are scanned, so a file's format is no matter. Minutes on the real home the first time; the
    blends' answer is kept by size and mtime (<home>/_cache/disk_blends.json). skip: folders whose mention doesn't count (a job folder naming itself)."""
    cache_f = Path(home) / "_cache" / "disk_blends.json"
    try:
        known = json.loads(cache_f.read_text())
    except (OSError, ValueError):
        known = {}
    seen, out = {}, set()
    skip = [os.path.realpath(s) + "/" for s in skip]
    for r in roots(home):
        for e, is_link in walk(r):
            ext = os.path.splitext(e.name)[1]
            if is_link or (ext not in TEXT and ext != ".blend") or any(e.path.startswith(s) for s in skip) \
                    or e.name == cache_f.name:
                continue
            try:
                if ext == ".blend":
                    st = e.stat()
                    k = f"{st.st_size}:{st.st_mtime_ns}"
                    old = known.get(e.path)
                    names = old[1] if old and old[0] == k else sorted(_blend_names(e.path))
                    seen[e.path] = [k, names]
                    out |= {os.path.splitext(n)[0] for n in names}
                else:
                    out |= {m.decode() for m in TOKEN.findall(Path(e.path).read_bytes())}
            except FileNotFoundError:
                continue
            except PermissionError as err:
                raise Refused(f"unreadable {e.path}: cannot tell what it names") from err
    if seen and cache_f.parent.is_dir():
        tmp = cache_f.with_name(f"{cache_f.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(seen))
        os.replace(tmp, cache_f)
    return out


class Guard:
    """One sweep's answer to "may this go?" (`why(entry)`: None, or the reason it stays)."""

    def __init__(self, home, refs: bool = False):
        self.home = Path(os.path.realpath(home))
        self.approved = approved(self.home)
        self.links = links(self.home)
        self.refs = references(self.home, skip=[self.home / d for d in SELF]) if refs else None
        self.open = open_paths()

    def recheck(self) -> None:
        """The live processes again, just before deleting (the scan of references takes a while)."""
        self.open = open_paths()

    def why(self, path) -> str | None:
        real = os.path.realpath(path)
        if os.path.islink(path) or not real.startswith(str(self.home) + "/"):
            return "a link, or outside the home"
        rel = os.path.relpath(real, self.home)
        for a in self.approved:
            if rel.split("/")[0] == a or a.strip("/").endswith("/" + rel) or rel == a.strip("/"):
                return "approved"
            if "/" in a:
                ap = os.path.realpath(a if os.path.isabs(a) else
                                      self.home / (a[10:] if a.startswith("workspace/") else a))
                if ap != str(self.home) and (real == ap or real.startswith(ap + "/") or ap.startswith(real + "/")):
                    return "approved"
        p = real
        while len(p) > len(str(self.home)):  # (the target itself, or a folder a link shares)
            if p in self.links:
                return f"linked from {self.links[p]}"
            p = os.path.dirname(p)
        for t, ln in self.links.items() if os.path.isdir(real) else ():
            if t.startswith(real + "/"):
                return f"linked from {ln}"
        if real in self.open or os.path.isdir(real) and any(o.startswith(real + "/") for o in self.open):
            return "open in a live process"
        return None

    def stage_approved(self, prefix: str, name: str) -> bool:
        rest = name[len(prefix):]
        return any(rest == a or rest.startswith(a + "_") for a in self.approved)
