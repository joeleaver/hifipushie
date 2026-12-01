"""SIGKILL at every line: a function run in a forked child that kills itself at the n-th line it executes of the given
files. Run as a program (test_disk_kills.py): `python disk_kill.py <what> <a new folder> ...`; a plain process, so that it
may fork. It ends without a word when no line breaks what is promised, and otherwise says at which one it did."""
import os
import signal
import subprocess
import sys
from pathlib import Path


def killed_at(n: int, files: set, fn) -> bool:
    """False: fn ended before its n-th line."""
    pid = os.fork()
    if pid == 0:
        left = [n]

        def line(frame, event, arg):
            if event == "line":
                left[0] -= 1
                if left[0] == 0:
                    print(f"{os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno} ", file=sys.stderr, end="", flush=True)
                    os.kill(os.getpid(), signal.SIGKILL)
            return line
        sys.settrace(lambda frame, event, arg: line if frame.f_code.co_filename in files else None)
        try:
            fn()
            os._exit(0)
        except BaseException as e:  # noqa: BLE001
            print(repr(e), file=sys.stderr, flush=True)
            os._exit(1)
    st = os.waitpid(pid, 0)[1]
    assert os.WIFSIGNALED(st) or os.WEXITSTATUS(st) == 0, f"line {n}: it failed by itself"
    return os.WIFSIGNALED(st)


def every_line(root: Path, files: set, scene) -> None:
    """scene(folder, kill): kill(fn) is called once, and says whether there was an n-th line."""
    n, last = 0, True
    while last:
        n += 1
        (root / str(n)).mkdir()

        def kill(fn):
            nonlocal last
            last = killed_at(n, files, fn)
        try:
            scene(root / str(n), kill)
        except AssertionError as e:
            raise SystemExit(f"killed at line {n}: {e}; there is {[str(p) for p in (root / str(n)).rglob('*')]}") from e
    assert n > 20, n  # (it was traced)


# ---- scratch folders
def scratch(root: Path, how: str) -> None:
    import shutil

    import disk_scratch as s
    s.pids = lambda: []
    content = {"work", "other", "sub", "sub/deep"}

    def made(r):
        pid = os.fork()
        if pid == 0:
            d = Path(s.scratch("suite_home_", r))
            (d / "sub").mkdir()
            for n in content - {"sub"}:
                (d / n).write_text("x")
            os.kill(os.getpid(), signal.SIGKILL)
        os.waitpid(pid, 0)
        return next(r.iterdir())

    def whole(d):
        return {str(p.relative_to(d)) for p in d.rglob("*")} >= content

    def scene(r, kill):
        d = made(r)
        kill(lambda: s.sweep_stale(r, "suite_home_"))
        there = list(r.iterdir())
        assert len(there) <= 1, "two of them"
        decided = not there or ".dead-" in there[0].name
        assert decided or whole(there[0]), "cut down before it was decided"
        if how == "used":
            p = subprocess.Popen(["sh", "-c", "echo; read x"], env={**os.environ, "HIFIPUSHIE_HOME": str(d)}, cwd="/",
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            p.stdout.readline()  # (it has its environment: until its exec is done it still has ours)
            s.pids = lambda: [p.pid]
            try:
                s.sweep_stale(r, "suite_home_")
            finally:
                p.kill()
                p.wait()
                p.stdin.close()
                p.stdout.close()
                s.pids = lambda: []
            assert decided or (list(r.iterdir()) == [d] and whole(d)), "not back where its user looks for it"
        elif how == "new" and not decided and there != [d]:
            d.mkdir()
            s.sweep_stale(r, "suite_home_")
            assert [p.name for p in r.iterdir()] == [d.name] and not list(d.iterdir()), "what is new at its path"
            d.rmdir()
        s.sweep_stale(r, "suite_home_")
        assert list(r.iterdir()) == [], "never swept"
    every_line(root, {s.__file__, shutil.__file__}, scene)


# ---- entries with a mark
def entry(home: Path, kind: str) -> tuple:
    """(the entry, its mark, what the mark vouches for)"""
    import disk_helpers
    from hifipushie import disk_kinds
    if kind != "job":
        d = disk_helpers.stage(home, kind)
        return disk_kinds.stages(home)[0], d / disk_kinds.STAGES[kind[:len(kind) - 1]], d / "scene.blend"
    d = home / "_cache" / "cloth" / "job_0123abcd"
    for n in ("param.toml", "job.json", "inputs_hash", "out/vert_1.bin"):
        disk_helpers.put(d / n)
    disk_helpers.put(d.parent / "0123abcd.npz")
    return disk_kinds.cloth_jobs(home)[0], d / "job.json", d / "param.toml"


def marks(root: Path, kind: str, at: str, then: str) -> None:
    from hifipushie import disk_evict

    def scene(home, kill):
        e, mark, data = entry(home, kind)
        assert e.files and e.why is None
        if at == "take":
            kill(lambda: disk_evict.Trash(home).take(e))
        elif at == "back":
            def back():
                t = disk_evict.Trash(home)
                t.take(e)
                t.close()
            kill(back)
        else:
            assert disk_evict.Trash(home).take(e)
            kill(lambda: disk_evict.recover(home, finish=False))
        rewritten = then != "again" and not mark.exists()
        if rewritten:  # (its writer finds no mark, writes anew, and is killed before its own)
            tmp = data.with_name("new") if then == "replaced" or not data.exists() else data
            tmp.write_text("another")
            os.replace(tmp, data)
        for _ in range(3):
            disk_evict.recover(home, finish=False)
            assert not (rewritten and mark.exists()), "the old mark beside what it does not vouch for"
        if rewritten:
            assert data.read_text() == "another", "the writer's own replaced"
            assert list((home / "_disk").glob("trash-*")), "the mark is nowhere"
        else:
            assert mark.exists() and all(f.exists() for f in e.files), "not all back"
            assert not list((home / "_disk").glob("trash-*")), "the trash never clears"
    every_line(root, {disk_evict.__file__}, scene)


# ---- apply
def apply(home: Path, lst: str, nth: str) -> None:
    """bin/disk apply, killed at the nth deletion after its COMMIT (0: before the first)."""
    from hifipushie import disk_cli, disk_protect, disk_scratch, store
    store.HOME = home
    disk_protect.DATA = home.parent / "data"
    disk_protect.checkouts = lambda: [home.parent / "repo"]
    disk_scratch.pids = lambda: []
    left, real = [int(nth)], Path.unlink

    def unlink(self, *a, **kw):
        if any(p.startswith("trash-") for p in self.parent.parts) and not self.parent.name.startswith("trash-"):
            if left[0] == 0:
                os.kill(os.getpid(), signal.SIGKILL)
            left[0] -= 1
        return real(self, *a, **kw)
    Path.unlink = unlink
    raise SystemExit(disk_cli.main(["apply", lst, "--delete"]) or "it was not killed")


if __name__ == "__main__":
    {"scratch": scratch, "marks": marks, "apply": apply}[sys.argv[1]](Path(sys.argv[2]), *sys.argv[3:])
