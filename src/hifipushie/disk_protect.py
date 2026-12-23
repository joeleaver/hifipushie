"""What the disk policy (disk.py) may never delete, whatever its age or budget.

- A model named in approved.json (the home's and the main checkout's), its stages, and any path named there.
- specs, history, references: KEEP_NAMES / KEEP_SUFFIXES, in any folder, and everything that is not a regular file.
- scene.blend (and any .blend), but for a live stage writer's own exactly as it saved it (disk_kinds.stage_synced).
- Anything a symlink resolves to or into (other homes share this one's caches by links), and everything under a link's
  target when the target is a folder. Links are looked for in the home, the data root and the checkouts.
- Files a live process has open, mapped, or names on its command line; a folder that is its working directory.
- What any file in the roots names (disk_refs: every file, read as bytes).

Not knowing is not a permission: a missing root (an unmounted data disk), a missing or unreadable approved.json, an
unreadable folder, file or process of ours refuses the sweep."""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from . import disk_scratch
from .disk_match import Words

KEEP_NAMES = {"spec.json", "approved.json", "approved.yaml", "human_refs.json", "blockin_rows.json"}
KEEP_DIRS = {"history", "refs", "_templates", "assets"}
KEEP_SUFFIXES = {".blend", ".pt", ".pt2", ".onnx", ".task", ".safetensors", ".ckpt", ".pth"}  # (scenes, weights)
SKIP_DIRS = {".git", "node_modules"}  # (and Python venvs: a pyvenv.cfg in it)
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
    """The repo's main checkout (first) and worktrees (their docs, examples and scripts name models and images)."""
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
            if not f.exists():
                continue
            at = Path(f.read_text().strip()).parent
            if at.is_dir():
                out.append(at)
            elif not at.parent.is_dir():  # (a removed worktree leaves its parent folder: this may be an unmounted disk)
                raise Refused(f"the worktree {at} is not there: mount its disk, or git worktree prune")
    return out


def roots(home: Path) -> list:
    """Where links and references to this home are looked for: the home, the data root, the checkouts.
    Never fewer: no setting takes a root away, it would take what its links and notes protect."""
    out = []
    for r in [home, data_root(), DATA, *checkouts()]:
        r = Path(os.path.realpath(r))
        if not r.is_dir() or not any(os.scandir(r)):  # (an empty one: a mount point with nothing mounted)
            raise Refused(f"{r} is missing or empty (not mounted?): what links or names the caches there cannot be seen")
        if not any(r == o or o in r.parents for o in out):
            out = [o for o in out if r not in o.parents] + [r]
    return out


def walk(root, files: bool = True):
    """(entry, is_link) of everything under root, not following links, the vendored trees skipped."""
    stack = [str(root)]
    while stack:
        top = stack.pop()
        try:
            it = list(os.scandir(top))
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError as e:
            raise Refused(f"unreadable folder {e.filename}: cannot tell what links or names the caches") from e
        if any(e.name == "pyvenv.cfg" for e in it):
            continue
        for e in it:
            if e.is_symlink():
                yield e, True
            elif e.is_dir(follow_symlinks=False):
                if e.name not in SKIP_DIRS:
                    stack.append(e.path)
            elif files:
                yield e, False


def approved(home: Path) -> tuple:
    """(every string in the entries of approved.json, all its text): the home's, the main checkout's workspace's,
    $HIFIPUSHIE_APPROVED. The last two must be there. The text is for models (disk_match.Words): its log and its notes
    name what was approved before and what an approval replaced. (Not for paths: "_cache" is in the text of one.)"""
    out: set = set()
    texts: list = []
    env = os.environ.get("HIFIPUSHIE_APPROVED")
    need = {checkouts()[0] / "workspace" / "approved.json", *([Path(env)] if env else [])}
    for f in {Path(home) / "approved.json"} | need:
        if not f.exists():
            if f in need or os.path.islink(f):
                raise Refused(f"no {f}: what is approved cannot be told")
            continue
        try:
            text = f.read_text()
            d = json.loads(text)
            stack = [d["approved"]]
            # (as it is, and with nothing escaped: an escape is no part of the word after it)
            texts += [text, re.sub(r"\\.", " ", json.dumps(d, ensure_ascii=False))]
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
    return out, Words("\n".join(texts))


def open_paths() -> set:
    """Real paths live processes have open, mapped, as their cwd, or name on their command lines."""
    out: set = set()
    for pid in disk_scratch.pids():
        try:
            links, text, maps = disk_scratch.proc_names(pid)
        except disk_scratch.CannotTell as e:
            raise Refused(str(e)) from e
        except OSError:  # (gone, or another user's: this home is ours alone)
            continue
        out.update(links)
        for ln in maps.splitlines():
            i = ln.find("/")
            if i > 0:
                out.add(ln[i:])
        for x in text.split(b"\0"):
            if x[:1] == b"/":
                name = os.fsdecode(x)
                try:
                    out.add(os.path.realpath(name))
                except OSError:  # (goes through another user's /proc/<pid> link, or a process that just ended: kept as spelled)
                    out.add(os.path.normpath(name))
    out.discard("/")
    return out


class Guard:
    """One sweep's answer to "may this go?" (`why(path)`: None, or the reason it stays)."""

    def __init__(self, home):
        self.home = Path(os.path.realpath(home))
        self.seen: dict = {}  # (the survey's index: looking again reads only what changed since)
        self.look()

    def look(self, within: float | None = None) -> None:
        """Everything, now: again after what is to go has been moved aside (the first survey takes minutes), then
        `within` so many seconds or not at all."""
        from . import disk_refs
        t = time.monotonic()
        until = None if within is None else t + within
        approved(self.home)  # (refuses at once where it would after the survey)
        self.links, self.refs = disk_refs.survey(self.home, self.seen, until)  # (first: it is the long one)
        self.approved, self.named = approved(self.home)
        self.open = open_paths()
        self.took = time.monotonic() - t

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

    def stage_approved(self, name: str) -> bool:
        """The stage of a model approved.json names (disk_match): `_<stage>_<model>`, or `_<stage>_<model>_<variant>` by
        any of its beginnings (what is the model and what the variant can't be told)."""
        rest = name.split("_", 2)[2] if name.startswith("_") and name.count("_") >= 2 else name
        ends = [m.start() for m in re.finditer(r"[_\-]", rest)] + [len(rest)]
        return any(e and rest[:e] in self.named for e in ends)
