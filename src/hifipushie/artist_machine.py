"""What this computer is: the version it runs, its GPU, Blender and disk, and whether Blender can render painted looks here."""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path


def artist_version() -> str:
    from importlib.metadata import PackageNotFoundError, version
    try:
        v = version("hifipushie")
    except PackageNotFoundError:
        v = "?"
    from .artist_update import running_sha
    sha = running_sha()[:12]
    return f"hifipushie {v}" + (f" (git {sha})" if sha else "")


GPU_VENDORS = {"0x10de": "nvidia", "0x1002": "amd", "0x8086": "intel"}
_VENDOR_SHORT = {"nvidia": "NVIDIA", "amd": "AMD", "intel": "Intel"}


def _lspci_name(slot: str) -> str:
    """The device's name from lspci (e.g. "Navi 31 [Radeon RX 7900 XTX]"; the vendor is added by the caller), or ""."""
    if not shutil.which("lspci"):
        return ""
    try:
        r = subprocess.run(["lspci", "-mm", "-s", slot], capture_output=True, text=True, timeout=10)
        f = re.findall(r'"([^"]*)"', r.stdout)  # class, vendor, device, ...
        return f[2].strip() if len(f) >= 3 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def gpu_info() -> dict | None:
    """{"vendor", "name", "vram_gb"} of the box's first display GPU, or None. NVIDIA via nvidia-smi; AMD / Intel /
    other from the kernel's DRM devices (/sys/class/drm/card*/device: vendor id, VRAM for amdgpu) named by lspci.
    (Before, only nvidia-smi was asked: an AMD runner reported gpu: null while the installer said "amd".)"""
    if shutil.which("nvidia-smi"):
        try:
            r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=10)
            first = r.stdout.strip().splitlines()[0].split(",")
            return {"vendor": "nvidia", "name": first[0].strip(), "vram_gb": round(float(first[1]) / 1024, 1)}
        except (OSError, subprocess.SubprocessError, IndexError, ValueError):
            pass
    for card in sorted(Path("/sys/class/drm").glob("card[0-9]*")):
        dev = card / "device"
        if "-" in card.name or not (dev / "vendor").exists():
            continue  # card0-DP-1 etc. are connectors, not devices
        try:
            vendor_id = (dev / "vendor").read_text().strip()
            slot = os.path.basename(os.path.realpath(dev))
        except OSError:
            continue
        vram = None
        try:
            vram = round(int((dev / "mem_info_vram_total").read_text()) / 1024 ** 3, 1)  # amdgpu only
        except (OSError, ValueError):
            pass
        vendor = GPU_VENDORS.get(vendor_id, "other")
        dev_name = _lspci_name(slot)
        name = f"{_VENDOR_SHORT[vendor]} {dev_name}" if vendor in _VENDOR_SHORT and dev_name else (dev_name or vendor_id)
        return {"vendor": vendor, "name": name, "vram_gb": vram}
    return None


def equipment(work_root: Path) -> dict:
    from . import resources  # container-aware: a hosted box's /proc shows the whole host
    ram = round(resources.meminfo()["total"], 1)
    gpu = gpu_info()
    blender = None
    try:
        from .render import BLENDER as BL
        r = subprocess.run([BL, "--version"], capture_output=True, text=True, timeout=30)
        m = re.search(r"Blender (\S+)", r.stdout)
        blender = m.group(1) if m else None
    except (OSError, subprocess.SubprocessError):
        pass
    work_root.mkdir(parents=True, exist_ok=True)
    return {"cpus": resources.cpus(), "ram_gb": ram, "gpu": gpu, "blender": blender,
            "disk_gb_free": round(shutil.disk_usage(work_root).free / 1024 ** 3, 1),
            "os": platform.platform()}


SOFTWARE_GL = ("llvmpipe", "softpipe", "swrast", "lavapipe", "software rasterizer")


def gpu_probe(timeout: float = 300.0, blender: str | None = None) -> dict:
    """Can this box's Blender render headless? A 64 px cube in Workbench (clay looks) and EEVEE (painted looks),
    run the way hifipushie runs Blender. {"workbench": "ok" | why, "eevee": "ok" | why, "renderer", "backend", ...}.
    EEVEE on a software rasterizer (Mesa llvmpipe: no usable GPU) counts as unavailable: painted looks would take
    minutes."""
    import tempfile
    from .render import BLENDER
    BL = blender or BLENDER
    script = Path(__file__).with_name("blender_probe.py")
    with tempfile.TemporaryDirectory(prefix="hifipushie-probe-") as tmp:
        try:
            r = subprocess.run([BL, "-b", "--factory-startup", "--python-exit-code", "1", "--python", str(script),
                                "--", tmp], capture_output=True, text=True, timeout=timeout)
        except (OSError, subprocess.SubprocessError) as e:
            why = f"blender didn't run: {e}"[:300]
            return {"workbench": why, "eevee": why}
    line = next((l for l in r.stdout.splitlines() if l.startswith("@@probe ")), None)
    if line is None:
        tail = " ".join((r.stdout + r.stderr).strip().splitlines()[-4:])
        why = f"blender exited {r.returncode} without a result: {tail}"[:500]
        return {"workbench": why, "eevee": why}
    res = json.loads(line[len("@@probe "):])
    renderer = (res.get("renderer") or "").lower()
    if res.get("eevee") == "ok" and any(s in renderer for s in SOFTWARE_GL):
        res["eevee"] = f"software rendering only ({res.get('renderer')}): no usable GPU for EEVEE"
    return res


def gpu_note(gpu: dict | None) -> str:
    """What the department/LLM must know when this box can't render painted looks (empty when it can)."""
    if gpu is None or gpu.get("eevee") == "ok":
        return ""
    note = (f"\nTHIS BOX HAS NO EEVEE ({gpu['eevee']}): painted looks are unavailable here. look with paint=true "
            "(the default, shading clay/flat) and style_check with colours=true (the default) will fail or crawl; "
            "use look(paint=false) or shading raking/curvature, and style_check(colours=false).")
    if gpu.get("workbench") != "ok":
        note += f" Clay looks are unavailable too (Workbench: {gpu['workbench']}): no look renders on this box."
    return note
