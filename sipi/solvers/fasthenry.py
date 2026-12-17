"""FastHenry adaptoru: via, akim donus yolu ve duzlem cifti icin L ve R cikarimi.

FastHenry 3 (MIT, FastFieldSolvers bakimli) ile quasi-statik 3D cozum yapar. Modeller
mm biriminde yazilir; bakir iletkenligi 5.8e7 S/m (FastHenry'de 5.8e4 1/(mm*ohm)).

Modeller
  via_self        Kaplamali via namlusu (tup, N serit) tek basina: kismi oz enduktans.
  via_pair_loop   Sinyal via'si + donus via'si; altta ideal kisa devre, port ustte.
                  Bu, sinyal via'sinin donus yolu ile birlikte gordugu dongu enduktansidir.
  plane_path      Iki duzlem (PWR/GND) arasinda kondansator via'larindan entegre
                  (IC) noktasina giden akim yolu: kondansator montaj + duzlem yayilma
                  enduktansi. PDN modelinde kondansator dalina seri eklenir.

Windows: FastFieldSolvers'in FastHenry2'si COM ile surulur (extools.find
"com:FastHenry2.Document" dondurur). Her iki yol da ayni Zc.mat dosyasini okur.
"""
from __future__ import annotations

import math
import re
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import extools

MU0 = 4e-7 * math.pi
SIGMA_CU_MM = 5.8e4    # 1/(mm*ohm)


@dataclass
class ZResult:
    freqs: np.ndarray                    # Hz
    z: list[np.ndarray]                  # her frekans icin port empedans matrisi (ohm)
    ports: list[str] = field(default_factory=list)

    @property
    def l_nh(self) -> np.ndarray:        # 1x1 icin frekansa gore enduktans (nH)
        return np.array([m[0, 0].imag / (2 * math.pi * f) * 1e9 for f, m in zip(self.freqs, self.z)])

    @property
    def r_mohm(self) -> np.ndarray:
        return np.array([m[0, 0].real * 1e3 for m in self.z])

    def at(self, f_hz: float) -> tuple[float, float]:
        """(L nH, R mohm) verilen frekansa en yakin noktada."""
        i = int(np.argmin(np.abs(self.freqs - f_hz)))
        return float(self.l_nh[i]), float(self.r_mohm[i])


# --------------------------------------------------------------------------- Zc.mat
_HDR = re.compile(r"Impedance matrix for frequency\s*=\s*([0-9.eE+-]+)\s+(\d+)\s*x\s*(\d+)")
_CPLX = re.compile(r"([+-]?[0-9.]+(?:[eE][+-]?\d+)?)\s*([+-]\s*[0-9.]+(?:[eE][+-]?\d+)?)j")


def parse_zc(text: str) -> ZResult:
    ports = re.findall(r"Row \d+:\s*(\S+)\s+to\s+(\S+)", text)
    freqs, mats = [], []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        m = _HDR.search(lines[i])
        if not m:
            i += 1
            continue
        f, nr, nc = float(m.group(1)), int(m.group(2)), int(m.group(3))
        rows = []
        for r in range(nr):
            vals = [complex(float(a), float(b.replace(" ", ""))) for a, b in _CPLX.findall(lines[i + 1 + r])]
            rows.append(vals[:nc])
        freqs.append(f)
        mats.append(np.array(rows))
        i += 1 + nr
    if not freqs:
        raise RuntimeError("Zc.mat okunamadi:\n" + text[:1000])
    return ZResult(np.array(freqs), mats, [f"{a}-{b}" for a, b in ports])


def run_inp(text: str, timeout: float = 900.0, workdir: str | Path | None = None) -> ZResult:
    exe = extools.require("fasthenry")
    with tempfile.TemporaryDirectory(prefix="sipi_fh_", dir=workdir) as d:
        inp = Path(d) / "model.inp"
        inp.write_text(text)
        if exe.startswith("com:"):
            _run_com(exe[4:], inp, timeout)
        else:
            r = extools.run([exe, inp.name], cwd=d, timeout=timeout)
            if not (Path(d) / "Zc.mat").exists():
                raise RuntimeError("FastHenry Zc.mat yazmadi:\n" + (r.stdout + r.stderr)[-2000:])
        return parse_zc((Path(d) / "Zc.mat").read_text(errors="replace"))


def _run_com(progid: str, inp: Path, timeout: float) -> None:     # pragma: no cover - Windows
    import win32con
    import win32file
    from win32com.client import dynamic

    # FastHenry2 exposes no type library. Without this, pywin32 invokes
    # zero-argument methods as properties and returns a bool instead.
    fh = dynamic.Dispatch(progid)
    fh._FlagAsMethod("IsRunning", "Stop", "Quit")
    try:
        if not fh.Run(f'"{inp}"'):
            raise RuntimeError("FastHenry2 simulasyonu baslatamadi")
        t0 = time.time()
        while fh.IsRunning():
            if time.time() - t0 > timeout:
                fh.Stop()
                raise TimeoutError("FastHenry2 zaman asimi")
            time.sleep(0.2)
        zc = inp.parent / "Zc.mat"
        if not zc.exists():          # FastHenry2 calisma klasorune yazabilir
            raise RuntimeError("FastHenry2 Zc.mat dosyasini model klasorune yazmadi")
    finally:
        fh.Quit()
        del fh
        # Quit is asynchronous. Wait until the server releases its working
        # directory before TemporaryDirectory tries to remove it.
        deadline = time.monotonic() + 5
        while True:
            try:
                handle = win32file.CreateFile(
                    str(inp.parent), win32con.DELETE,
                    win32con.FILE_SHARE_READ | win32con.FILE_SHARE_WRITE | win32con.FILE_SHARE_DELETE,
                    None, win32con.OPEN_EXISTING, win32con.FILE_FLAG_BACKUP_SEMANTICS, None)
            except win32file.error as exc:
                if exc.winerror != 32 or time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
            else:
                handle.Close()
                break


# --------------------------------------------------------------------------- yapi taslari
def _header(title: str, freqs: tuple[float, float, float]) -> list[str]:
    return [f"* {title}", ".units mm", f".default sigma={SIGMA_CU_MM:g}"]


def _freq(fmin: float, fmax: float, ndec: float) -> str:
    return f".freq fmin={fmin:g} fmax={fmax:g} ndec={ndec:g}"


def _tube(tag: str, x: float, y: float, z0: float, z1: float, d: float, plating: float,
          n: int = 12) -> list[str]:
    """Kaplamali via namlusu: cap d (dis), kaplama kalinligi, n serit. Uc dugumler
    <tag>_t (z1) ve <tag>_b (z0)'de .equiv ile birlestirilir."""
    out = []
    r = d / 2 - plating / 2
    w = 2 * math.pi * r / n * 0.98
    for k in range(n):
        a = 2 * math.pi * k / n
        cx, cy = x + r * math.cos(a), y + r * math.sin(a)
        wx, wy = -math.sin(a), math.cos(a)        # serit genisligi teget yonde
        out += [f"N{tag}b{k} x={cx:.6f} y={cy:.6f} z={z0:.6f}",
                f"N{tag}t{k} x={cx:.6f} y={cy:.6f} z={z1:.6f}",
                f"E{tag}{k} N{tag}b{k} N{tag}t{k} w={w:.6f} h={plating:.6f} wx={wx:.6f} wy={wy:.6f} wz=0 "
                f"nwinc=1 nhinc=1"]
    out += [f".equiv N{tag}_b " + " ".join(f"N{tag}b{k}" for k in range(n)),
            f".equiv N{tag}_t " + " ".join(f"N{tag}t{k}" for k in range(n))]
    out.insert(0, f"N{tag}_b x={x:.6f} y={y:.6f} z={z0:.6f}")
    out.insert(1, f"N{tag}_t x={x:.6f} y={y:.6f} z={z1:.6f}")
    return out


# --------------------------------------------------------------------------- modeller
def via_self_inp(h: float, d: float, plating: float = 0.025, f=(1e6, 10e9, 1)) -> str:
    lines = _header("tek via namlusu", f) + _tube("v", 0, 0, 0, h, d, plating)
    lines += [".external Nv_b Nv_t", _freq(*f), ".end"]
    return "\n".join(lines) + "\n"


def via_pair_inp(h: float, d: float, pitch: float, plating: float = 0.025, f=(1e6, 10e9, 1)) -> str:
    lines = _header("sinyal + donus via dongusu", f)
    lines += _tube("s", 0, 0, 0, h, d, plating) + _tube("g", pitch, 0, 0, h, d, plating)
    lines += [".equiv Ns_b Ng_b", ".external Ns_t Ng_t", _freq(*f), ".end"]
    return "\n".join(lines) + "\n"


def plane_path_inp(size: tuple[float, float], z_pwr: float, z_gnd: float, cap_xy: tuple[float, float],
                   cap_pitch: float, ic_xy: tuple[float, float], via_d: float, z_top: float,
                   t_cu: float = 0.035, plating: float = 0.025, seg: int = 40,
                   f=(1e6, 1e9, 1)) -> str:
    """Kondansator (ust yuzeyde, iki via) -> PWR/GND duzlemleri -> IC portu.

    z ekseni yukari; z_top ust yuzey, z_pwr ve z_gnd duzlem orta duzlemleri (z_top'tan asagida).
    Kondansator govdesi ideal kisa devre (.equiv) kabul edilir: olculen deger kondansatorun
    montaj + yayilma enduktansidir; ESL ayrica eklenir.
    """
    W, Hh = size
    lines = _header("duzlem cifti uzerinden kondansator -> IC yolu", f)
    (cx, cy), (ix, iy) = cap_xy, ic_xy
    for name, z in (("p", z_pwr), ("g", z_gnd)):
        lines += [f"G{name} x1=0 y1=0 z1={z:.6f} x2={W:.6f} y2=0 z2={z:.6f} x3={W:.6f} y3={Hh:.6f} z3={z:.6f}",
                  f"+ thick={t_cu:.6f} seg1={seg} seg2={seg}",
                  f"+ n{name}cap ({cx + (cap_pitch / 2 if name == 'p' else -cap_pitch / 2):.6f},{cy:.6f},{z:.6f})",
                  f"+ n{name}ic ({ix:.6f},{iy:.6f},{z:.6f})"]
    # kondansator via'lari: PWR padinden PWR duzlemine, GND padinden GND duzlemine
    lines += _tube("cp", cx + cap_pitch / 2, cy, z_pwr, z_top, via_d, plating)
    lines += _tube("cg", cx - cap_pitch / 2, cy, z_gnd, z_top, via_d, plating)
    lines += [".equiv Ncp_b npcap", ".equiv Ncg_b ngcap",
              ".equiv Ncp_t Ncg_t",                   # kondansator govdesi (ideal)
              ".external npic ngic", _freq(*f), ".end"]
    return "\n".join(lines) + "\n"


def via_self(h: float, d: float, plating: float = 0.025, f=(1e6, 10e9, 1)) -> ZResult:
    return run_inp(via_self_inp(h, d, plating, f))


def via_pair_loop(h: float, d: float, pitch: float, plating: float = 0.025, f=(1e6, 10e9, 1)) -> ZResult:
    return run_inp(via_pair_inp(h, d, pitch, plating, f))


def plane_path(**kw) -> ZResult:
    return run_inp(plane_path_inp(**kw))


# --------------------------------------------------------------------------- analitik karsilik
def l_self_tube_nh(h: float, d: float) -> float:
    """Ince cidarli tup (yuksek frekans, akim yuzeyde) kismi oz enduktansi, Rosa/Grover:
    L = mu0 h/(2 pi) [asinh(h/r) - sqrt(1+(r/h)^2) + r/h]. mm -> nH."""
    r = d / 2
    return MU0 * h * 1e-3 / (2 * math.pi) * (math.asinh(h / r) - math.sqrt(1 + (r / h) ** 2) + r / h) * 1e9


def m_parallel_nh(h: float, p: float) -> float:
    """Ayni boydaki iki paralel filamanin karsilikli enduktansi (Grover). mm -> nH."""
    return MU0 * h * 1e-3 / (2 * math.pi) * (math.asinh(h / p) - math.sqrt(1 + (p / h) ** 2) + p / h) * 1e9


def via_pair_loop_nh(h: float, d: float, pitch: float) -> float:
    """Kismi enduktans yontemi: L_dongu = 2 (L_oz - M)."""
    return 2.0 * (l_self_tube_nh(h, d) - m_parallel_nh(h, pitch))


def via_johnson_nh(h: float, d: float) -> float:
    """Howard Johnson'in pratik formulu: L = 5.08 h [ln(4h/d) + 1] nH, h ve d inc."""
    hi, di = h / 25.4, d / 25.4
    return 5.08 * hi * (math.log(4 * hi / di) + 1)


def plane_pair_spreading_nh(d_planes: float, s: float, r1: float, r2: float) -> float:
    """Sonsuz duzlem cifti icinde iki via arasi yayilma enduktansi:
    L = mu0 d/(2 pi) ln(s^2/(r1 r2)). mm -> nH."""
    return MU0 * d_planes * 1e-3 / (2 * math.pi) * math.log(s * s / (r1 * r2)) * 1e9


def via_transition_inp(z_top: float, z_ref1: float, z_end: float, z_ref2: float, d: float,
                       antipad: float, return_pitch: float, w_trace: float = 0.15,
                       lead: float = 0.5, t_plane: float = 0.035, plating: float = 0.025,
                       size: float = 4.0, seg: int = 40, f=(1e8, 1e10, 1)) -> str:
    """Katmanlar arasi sinyal gecisi ve donus yolu (FastHenry).

    Sinyal: ust katmanda kisa iz (lead) -> via namlusu (z_top..z_end) -> alt katmanda kisa iz.
    Donus: ust izin referans duzlemi (z_ref1, antipad delikli) -> donus (stitching) via'si ->
    alt izin referans duzlemi (z_ref2). Alt izin ucu z_ref2 duzlemine kisa devre edilir; port
    ust izin basi ile z_ref1 duzlemi arasindadir. Sonuc: gecisin dongu L ve R degeri.
    z yukari pozitif, mm.
    """
    L = size / 2
    out = _header("katman gecisi + donus via'si", f)
    def plane(name, z, hole):
        g = [f"G{name} x1={-L} y1={-L} z1={z:.6f} x2={L} y2={-L} z2={z:.6f} x3={L} y3={L} z3={z:.6f}",
             f"+ thick={t_plane} seg1={seg} seg2={seg}"]
        if hole:
            g.append(f"+ hole circle (0,0,{z:.6f},{antipad / 2:.6f})")
        return g
    out += plane("r1", z_ref1, True)
    out += [f"+ nr1port ({-lead:.6f},0,{z_ref1:.6f})", f"+ nr1ret ({return_pitch:.6f},0,{z_ref1:.6f})"]
    out += plane("r2", z_ref2, z_end < z_ref2 < z_top)          # alt duzlem via'nin icinden geciyorsa delik
    out += [f"+ nr2end (0,{lead:.6f},{z_ref2:.6f})", f"+ nr2ret ({return_pitch:.6f},0,{z_ref2:.6f})"]
    out += _tube("s", 0, 0, z_end, z_top, d, plating)
    out += _tube("r", return_pitch, 0, z_ref2, z_ref1, d, plating)
    out += [f"Na x={-lead:.6f} y=0 z={z_top:.6f}", f"Nb x=0 y={lead:.6f} z={z_end:.6f}",
            f"Eta Na Ns_t w={w_trace} h=0.035 nwinc=3 nhinc=1",
            f"Etb Ns_b Nb w={w_trace} h=0.018 nwinc=3 nhinc=1",
            ".equiv Nb nr2end", ".equiv Nr_t nr1ret", ".equiv Nr_b nr2ret",
            ".external Na nr1port", _freq(*f), ".end"]
    return "\n".join(out) + "\n"


def via_transition(**kw) -> ZResult:
    return run_inp(via_transition_inp(**kw))
