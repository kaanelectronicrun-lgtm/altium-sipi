"""Harici EM/devre araclarini bulma ve calistirma (FasterCap, FastHenry, ngspice).

Arama sirasi (her arac icin):
  1. Ortam degiskeni: SIPI_FASTERCAP, SIPI_FASTHENRY, SIPI_NGSPICE (tam dosya yolu)
  2. Proje kokundeki emtools.json (KUR_EMTOOLS.bat yazar): {"fastercap": "...", ...}
  3. PATH uzerindeki bilinen adlar
  4. Windows'ta bilinen kurulum klasorleri (FastFieldSolvers, Spice64, KiCad)

Windows'ta FastHenry2 (FastFieldSolvers) konsol programi degil, COM ile surulur
("FastHenry2.Document"). Bu durumda ``find("fasthenry")`` "com:FastHenry2.Document"
dondurur ve fasthenry.py COM yolunu kullanir (pywin32 gerekir).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ENV = {"fastercap": "SIPI_FASTERCAP", "fasthenry": "SIPI_FASTHENRY", "ngspice": "SIPI_NGSPICE"}
NAMES = {
    "fastercap": ["FasterCap", "fastercap", "FasterCap.exe"],
    "fasthenry": ["fasthenry", "FastHenry", "fasthenry.exe"],
    "ngspice": ["ngspice", "ngspice_con.exe", "ngspice.exe"],
}
WIN_DIRS = {
    "fastercap": [r"%ProgramFiles%\FastFieldSolvers\FasterCap", r"%ProgramFiles(x86)%\FastFieldSolvers\FasterCap",
                  r"%LOCALAPPDATA%\FastFieldSolvers\FasterCap"],
    "fasthenry": [r"%ProgramFiles%\FastFieldSolvers\FastHenry2", r"%ProgramFiles(x86)%\FastFieldSolvers\FastHenry2"],
    "ngspice": [r"C:\Spice64\bin", r"%ProgramFiles%\Spice64\bin", r"%LOCALAPPDATA%\Spice64\bin"],
}
COM_FASTHENRY = "com:FastHenry2.Document"


class ToolMissing(RuntimeError):
    pass


def _config_file() -> Path | None:
    env = os.environ.get("SIPI_EMTOOLS")
    cands = [Path(env)] if env else []
    here = Path(__file__).resolve()
    cands += [p / "emtools.json" for p in here.parents[:4]]
    cands.append(Path.cwd() / "emtools.json")
    for c in cands:
        if c.is_file():
            return c
    return None


def find(tool: str) -> str | None:
    """Aracin calistirilabilir yolunu (ya da COM adini) dondurur; yoksa None."""
    v = os.environ.get(ENV[tool])
    if v:
        return v
    cfg = _config_file()
    if cfg:
        try:
            v = json.loads(cfg.read_text(encoding="utf-8")).get(tool)
            if v and (v.startswith("com:") or Path(v).is_file()):
                return v
        except (json.JSONDecodeError, OSError):
            pass
    for n in NAMES[tool]:
        p = shutil.which(n)
        if p:
            return p
    if sys.platform == "win32":
        for d in WIN_DIRS[tool]:
            d = Path(os.path.expandvars(d))
            for n in NAMES[tool]:
                if (d / n).is_file():
                    return str(d / n)
        if tool == "fasthenry" and _com_registered("FastHenry2.Document"):
            return COM_FASTHENRY
    return None


def _com_registered(progid: str) -> bool:
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid))
        return True
    except OSError:
        return False


def require(tool: str) -> str:
    p = find(tool)
    if not p:
        raise ToolMissing(
            f"{tool} bulunamadi. {ENV[tool]} ortam degiskenini ayarlayin, emtools.json'a yazin "
            f"ya da KUR_EMTOOLS.bat'i calistirin.")
    return p


@dataclass
class RunResult:
    stdout: str
    stderr: str
    returncode: int


def run(cmd: list[str], cwd: str | Path, timeout: float = 600.0) -> RunResult:
    r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout,
                       errors="replace")
    return RunResult(r.stdout, r.stderr, r.returncode)


def version(tool: str) -> str | None:
    """Aracin surum satirini dondurur (bulunamazsa None)."""
    p = find(tool)
    if not p:
        return None
    if p.startswith("com:"):
        return "FastHenry2 (COM)"
    try:
        if tool == "ngspice":
            out = run([p, "-v"], cwd=Path.cwd(), timeout=30).stdout
            for line in out.splitlines():
                if "ngspice-" in line:
                    return line.strip("* ").strip()
        elif tool == "fastercap":
            r = run([p, "-bv"], cwd=Path.cwd(), timeout=30)
            for line in (r.stdout + r.stderr).splitlines():
                if "version" in line.lower():
                    return line.strip()
        else:
            r = run([p], cwd=Path.cwd(), timeout=30)
            for line in (r.stdout + r.stderr).splitlines():
                if "FastHenry" in line:
                    return line.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    return Path(p).name


def available() -> dict[str, str | None]:
    return {t: version(t) for t in ENV}
