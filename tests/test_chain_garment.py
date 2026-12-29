"""chain_net / chain_garment: lengths exact, seams one node, no fit input, refusals name a line, mirror two-way (the collapse),
and the MCP layer offers no other way to start a garment."""
import asyncio
import re

import numpy as np
import pytest

from hifipushie import chain_garment as cg, server
from hifipushie import mcp_app, tools_cloth


REMOVED = ("fit_garment", "style_garment", "release_garment", "arrange_garment", "dress", "look_cloth", "check_garment",
           "check_garment_reference", "game_garment",
           "design_garment", "look_pattern", "alter_pattern", "garment_reference", "garment_from_reference",
           "garment_reference_brief")


def test_only_path_for_clothes():
    """A blind agent asking how to make clothes lands on the chain path. The older routes (fit on a form, a styled fit,
    a sim, what read their results) are deleted, not gated: no tool, no guide section, no switch that brings them back."""
    for q in ("make a shirt", "fit a garment", "dress the character", "drape a jacket on the body", "clothes", "simulate cloth"):
        t = server.find_tool(q, limit=8)
        # (T4: a garment starts at its reading; a shirt at the one-step tool, which says where its collar goes)
        assert "garment_plan" in t and ("dress_build" if q == "make a shirt" else "chain_garment") in t, (q, t)
        names = re.findall(r"^\d+\. (\w+) ", t, re.M)
        assert not set(names) & set(REMOVED), (q, names)
    full = server.find_tool("")
    for g in REMOVED:
        assert not re.search(r"\b" + g + r"\b", full)
    assert "chain_garment" in full
    ins = server.mcp.instructions
    assert "chain_garment" in ins and not any(re.search(r"\b" + g + r"\b", ins) for g in REMOVED if g != "dress") and "dress(" not in ins
    for g in REMOVED:
        assert g not in mcp_app._TOOLS and not hasattr(server, g), g
        with pytest.raises(ValueError, match="no tool"):
            asyncio.run(server.call_tool(g, {}))
        with pytest.raises(ValueError):
            server.guide(g)
    assert not hasattr(server, "GATED_CLOTH") and not hasattr(server, "LEGACY_CLOTH")
    for topic in ("cloth", "cloth_tools", "cloth_construction", "spec", "tools", ""):
        t = server.guide(topic)
        assert not any(re.search(r"\b" + g + r"\b", t) for g in REMOVED if g != "dress") and "dress(" not in t, topic
    assert "chain_garment" in server.guide("cloth")
    for t in ("pattern_check", "review_view", "chain_garment", "look_chain"):
        s = server.guide(t)
        assert not any(re.search(r"\b" + g + r"\b", s) for g in REMOVED if g != "dress") and "dress`" not in s, t


def test_chain_tool_strict_arguments():
    with pytest.raises(ValueError, match="closed"):
        server.chain_garment("x", "y", wear="half")
    with pytest.raises(ValueError, match="only with"):
        server.chain_garment("x", "y", wear="closed", opening=1.5)
    with pytest.raises(ValueError, match="1.0"):
        server.chain_garment("x", "y", wear="open", opening=9)


def _job_model(monkeypatch, tmp_path, script: str):
    """The job path on a stub worker: the real tool, spawn and status files; no build, no gate."""
    import json
    import subprocess
    import sys
    from hifipushie import store
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setattr(store, "load", lambda n: {"bones": {}, "cloth": {"shirt": {"design": {"kind": "shirt"}}}})
    calls = []

    def spawn(d, name, garment, w):
        calls.append(w)
        code = ("import json,sys,time,pathlib\nd=pathlib.Path(sys.argv[1])\ndef put(**k):\n st=json.loads((d/'status.json').read_text())\n"
                " st.update(k)\n (d/'status.json').write_text(json.dumps(st))\n" + script)
        return subprocess.Popen([sys.executable, "-c", code, str(d)]).pid

    monkeypatch.setattr(tools_cloth, "_chain_spawn", spawn)
    return calls, json


def test_job_answers_at_once_and_a_poll_never_starts_a_second(monkeypatch, tmp_path):
    calls, _ = _job_model(monkeypatch, tmp_path, "put(stage='building')\ntime.sleep(4)\nput(stage='done', reads={})\n")
    monkeypatch.setattr(tools_cloth, "_chain_gate", lambda *a: None)
    t = server.chain_garment("m", "shirt", wait=0)
    assert 'next: call_tool("chain_garment"' in t and '"wear": "closed"' in t
    t = server.chain_garment("m", "shirt", wait=0)
    assert len(calls) == 1 and "next: call_tool" in t
    t = server.chain_garment("m", "shirt", wait=20)
    assert "built and hung" in t and "look_chain" in t and len(calls) == 1
    t = server.chain_garment("m", "shirt", wait=0)  # a finished job answers with its result
    assert "built and hung" in t and len(calls) == 1
    server.chain_garment("m", "shirt", wait=0, rebuild=True)
    assert len(calls) == 2


def test_a_design_defaults_to_the_fit_it_drafts():
    from hifipushie import garment_design as gd
    assert gd.resolve({"kind": "shirt", "from": "simon"})["fit"] == "regular"
    assert gd.resolve({"kind": "shirt", "from": "simon", "fit": "slim"})["fit"] == "slim"


# ---- the pre-sim STRUCTURE gate (C279): judge the build, never the hang

class _Pat:  # (module level: the saved build pickles them, as it pickles the real ones)
    M = {"names": ["front.L"], "piece": [0, 0, 0], "F": [[0, 1, 2]]}


class _Body:
    V, T, at = np.zeros((3, 3)), np.array([[0, 1, 2]]), {"hps.L": [0.06, 0.0, 1.5]}


_SEEN: dict = {}


class _Build:
    def __init__(self, pat, body, wear, log=None):
        _SEEN["build"] += 1
        self.pat, self.body, self.log = pat, body, log
        self.X, self.reads, self.wear = np.zeros((3, 3)), {"threads": dict(_SEEN["build_threads"])}, wear

    def run(self):
        pass

    def gate_lengths(self):
        pass

    def write_job(self, jd, fabric, name=""):
        return jd

    def finish_hang(self, V):
        self.reads["threads"] = dict(_SEEN["hang_threads"])
        return np.ones((3, 3))


def _stub_worker(monkeypatch, tmp_path, verdict: str, hang_over: int = 0, build_over: int = 0):
    """cg.worker on stubs: no build, no ZOZO; the structure check answers `verdict` (a waived row passes). Returns counts."""
    import contextlib
    from hifipushie import chain_structure as cs, resources, store, zozo_hang as zh
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setenv("HIFIPUSHIE_APPROVED", str(tmp_path / "approved.json"))
    monkeypatch.delenv("HIFIPUSHIE_PRESIM_APPROVAL", raising=False)
    monkeypatch.setattr(resources, "heavy", lambda *a, **k: contextlib.nullcontext())
    _SEEN.clear()
    _SEEN.update(hang=0, check=0, build=0, build_threads={"p99_pct": 0.5, "max_pct": 1.0, "over_cap": build_over, "faces": 100},
                 hang_threads={"p99_pct": 1.9, "max_pct": 6.1 if hang_over else 1.9, "over_cap": hang_over, "faces": 100})

    def check(X, M, bV, bT, at, wear, plan, waive):
        _SEEN["check"] += 1
        _SEEN["waive"] = waive
        ok = verdict == "PASS" or "collar_under_jaw" in (waive or {})
        rows = [{"id": "collar_under_jaw", "status": "PASS" if verdict == "PASS" else "FAIL", "stage": 1, "ours": {},
                 **({"waived": waive["collar_under_jaw"]} if verdict != "PASS" and ok else {})}]
        return {"verdict": "PASS" if verdict == "PASS" else "PASS_WAIVED" if ok else "FAIL", "rows": rows, "reads": {}}

    def run(jd, log=None, timeout=0):
        _SEEN["hang"] += 1
        return {"V": np.ones((3, 3))}, None

    monkeypatch.setattr(cg, "load_garment", lambda m, g: (_Pat(), _Body(), {}))
    monkeypatch.setattr(cg, "GarmentBuild", _Build)
    monkeypatch.setattr(cs, "check", check)
    monkeypatch.setattr(cs, "load_plan", lambda m, g: None)
    monkeypatch.setattr(zh, "run", run)
    return _SEEN


# ---- step 7a (pre-sim approval) and step 8 (threads past the cap): T2

def _presim_model(monkeypatch, tmp_path, verdict="PASS", **kw):
    """The real tool and the real worker, in-process on the stub build; the record ready up to step 6."""
    import os
    from hifipushie import garment_record as gr, store
    seen = _stub_worker(monkeypatch, tmp_path, verdict, **kw)
    monkeypatch.setattr(store, "load", lambda n: {"bones": {}, "cloth": {"shirt": {"design": {"kind": "shirt"}}}})
    monkeypatch.setattr(tools_cloth, "_chain_gate", lambda *a: None)
    for sid in ("0", "1", "2", "3", "4", "5", "6"):  # (drape first: 5 / 6 are garment_mark / garment_cut, before the build)
        gr.write("m", "shirt", sid, "done", output={"n": sid})
    calls = []

    def spawn(d, name, garment, w):
        calls.append(w)
        cg.worker(name, garment, w)
        return os.getpid()
    monkeypatch.setattr(tools_cloth, "_chain_spawn", spawn)
    return seen, calls


def _approve_7a(tmp_path):
    import json
    from hifipushie import garment_record as gr
    rec = gr.load("m", "shirt")
    (tmp_path / "approved.json").write_text(json.dumps({"approved": {"garment/m.shirt.7a": {
        "model": f"{gr.path('m', 'shirt')}#{rec['steps']['7a']['digest']}", "by": "joe"}}, "log": []}))


def test_presim_awaits_approval_then_resumes_from_the_saved_build(monkeypatch, tmp_path):
    from hifipushie import garment_record as gr
    seen, calls = _presim_model(monkeypatch, tmp_path)
    t = server.chain_garment("m", "shirt", wait=5)
    d = cg.job_dir("m", "shirt", "closed")
    assert cg.status(d)["stage"] == "awaiting_approval" and seen["hang"] == 0 and not (d / "final.pkl").exists()
    assert "STOPPED BEFORE THE HANG" in t and "bin/approve add garment m.shirt.7a" in t and "never approves" in t
    assert "sheet.png" in t and gr.load("m", "shirt")["steps"]["7a"]["status"] == "done"
    t = server.chain_garment("m", "shirt", wait=5)  # (not approved: the same answer, nothing started)
    assert len(calls) == 1 and "STOPPED BEFORE THE HANG" in t
    _approve_7a(tmp_path)
    t = server.chain_garment("m", "shirt", wait=5)
    assert calls[-1].get("resume") == "approved" and cg.status(d)["stage"] == "done", t
    assert seen["build"] == 1 and seen["check"] == 1 and seen["hang"] == 1  # (resumed: never rebuilt, never re-read)
    s = gr.states(gr.load("m", "shirt"))
    assert s["7a"]["status"] == "approved" and s["8"]["status"] == "done" and "built and hung" in t
