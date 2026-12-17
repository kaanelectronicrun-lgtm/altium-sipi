"""openEMS ile katman gecis via'sinin 3D full-wave dogrulamasi.

Yapi (z yukari, alt sinir = alt referans duzlemi, PEC):
  ust katman izi (microstrip, ref: ust duzlem)  ->  via  ->  ic katman izi (stripline)
  ust duzlemde antipad deligi, iki duzlemi baglayan bir donus (stitching) via'si.
Portlar: iki ucta 50 ohm lumped port. Sonuc: S-parametreleri (Touchstone) ve bu S
parametrelerine pi esdeger devresinin (L, C) uydurulmasi; boylece FastHenry/FasterCap
degerleriyle ayni buyukluk karsilastirilir.

openEMS Python modulu ayri bir ortamda olabilir; bu yuzden simulasyon kendi basina calisan
bir betik olarak yazilir ve alt surec olarak calistirilir (extools.find("openems_python")).
"""
from __future__ import annotations

import json
import math
import os
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np


@dataclass
class ViaGeom:
    # dielektrikler (alttan uste) ve bakir
    h_bot: float = 0.2        # alt duzlem - ic iz arasi (mm)
    er_bot: float = 4.1
    t_in: float = 0.018       # ic iz bakiri
    h_mid: float = 0.2        # ic iz - ust duzlem
    er_mid: float = 4.4
    t_plane: float = 0.035
    h_top: float = 0.1        # ust duzlem - ust iz
    er_top: float = 4.1
    w_top: float = 0.17
    w_in: float = 0.16
    drill: float = 0.2
    pad: float = 0.45
    antipad: float = 0.75
    return_pitch: float = 1.0
    lead: float = 5.0         # her iki iz uzunlugu (mm)
    f_max: float = 20e9
    tan_d: float = 0.0        # kayipsiz karsilastirma

    @property
    def z_in(self):           # ic iz (sac) yuksekligi
        return self.h_bot

    @property
    def z_plane(self):
        return self.h_bot + self.t_in + self.h_mid

    @property
    def z_top(self):
        return self.z_plane + self.t_plane + self.h_top


SCRIPT = r'''
import json, os, sys, numpy as np
from CSXCAD import ContinuousStructure
from openEMS import openEMS
from openEMS.physical_constants import C0
P = json.loads(sys.argv[1]); out = sys.argv[2]
unit = 1e-3
zi, zp, zt = P["z_in"], P["z_plane"], P["z_top"]
L = P["lead"]; ymax = 3.0; xmin, xmax = -L - 1.0, L + 1.0; ztop_air = zt + 2.0
fdtd = openEMS(NrTS=60000, EndCriteria=1e-4)
fdtd.SetGaussExcite(P["f_max"] / 2, P["f_max"] / 2)
fdtd.SetBoundaryCond(["MUR", "MUR", "MUR", "MUR", "PEC", "MUR"])
csx = ContinuousStructure(); fdtd.SetCSX(csx)
mesh = csx.GetGrid(); mesh.SetDeltaUnit(unit)
pec = csx.AddMetal("pec")
d1 = csx.AddMaterial("bot", epsilon=P["er_bot"]); d1.AddBox([xmin, -ymax, 0], [xmax, ymax, zi], priority=1)
d2 = csx.AddMaterial("mid", epsilon=P["er_mid"]); d2.AddBox([xmin, -ymax, zi], [xmax, ymax, zp], priority=1)
d3 = csx.AddMaterial("top", epsilon=P["er_top"]); d3.AddBox([xmin, -ymax, zp], [xmax, ymax, zt], priority=1)
# ust duzlem (antipad delikli): delik = hava degil dielektrik; duzlemi dort parca + delik
# etrafindaki halkayi poligonla olustur
ra = P["antipad"] / 2
n = 48
ang = np.linspace(0, 2 * np.pi, n, endpoint=False)
# delikli duzlem: kare - daire; CSXCAD'de oncelikle: once duzlem (pec, p=10), sonra delik
# icine dielektrik (p=11) koymak sac geometride ise yarar
pec.AddBox([xmin, -ymax, zp], [xmax, ymax, zp], priority=10)
hole = csx.AddMaterial("hole", epsilon=P["er_mid"])
hole.AddPolygon([ra * np.cos(ang), ra * np.sin(ang)], "z", zp, priority=11)
# izler (sac)
w1, w2 = P["w_top"], P["w_in"]
pec.AddBox([-L, -w1 / 2, zt], [0, w1 / 2, zt], priority=20)
pec.AddBox([0, -w2 / 2, zi], [L, w2 / 2, zi], priority=20)
# pad'ler
rp = P["pad"] / 2
pec.AddPolygon([rp * np.cos(ang), rp * np.sin(ang)], "z", zt, priority=20)
pec.AddPolygon([rp * np.cos(ang), rp * np.sin(ang)], "z", zi, priority=20)
# via namlulari (dolu silindir)
r = P["drill"] / 2
pec.AddCylinder([0, 0, zi], [0, 0, zt], r, priority=20)
pec.AddCylinder([0, P["return_pitch"], 0], [0, P["return_pitch"], zp], r, priority=20)
# portlar: ust iz ucu -> ust duzlem, ic iz ucu -> alt duzlem
port1 = fdtd.AddLumpedPort(1, 50, [-L, -w1 / 2, zp], [-L, w1 / 2, zt], "z", excite=1.0, priority=30)
port2 = fdtd.AddLumpedPort(2, 50, [L, -w2 / 2, 0], [L, w2 / 2, zi], "z", excite=0, priority=30)
# mesh
res = C0 / (P["f_max"] * np.sqrt(max(P["er_bot"], P["er_mid"], P["er_top"]))) / unit / 20
fine = 0.03
xs = list(np.arange(-0.6, 0.61, fine)) + [-L, L, xmin, xmax, -L - 0.1, L + 0.1]
mesh.AddLine("x", xs); mesh.SmoothMeshLines("x", min(res, 0.15), 1.3)
ys = list(np.arange(-0.6, 0.61, fine)) + list(P["return_pitch"] + np.array([-0.15, -0.1, -0.05, 0, 0.05, 0.1, 0.15])) \
    + [-w1 / 2, w1 / 2, -w2 / 2, w2 / 2, -ymax, ymax]
mesh.AddLine("y", ys); mesh.SmoothMeshLines("y", min(res, 0.15), 1.3)
zs = list(np.linspace(0, zi, 5)) + list(np.linspace(zi, zp, 5)) + list(np.linspace(zp, zt, 4)) + [ztop_air]
mesh.AddLine("z", zs); mesh.SmoothMeshLines("z", min(res, 0.2), 1.3)
nx, ny, nz = (len(mesh.GetLines(a)) for a in "xyz")
sim = os.path.join(out, "sim")
fdtd.Run(sim, cleanup=True, verbose=0)
f = np.linspace(1e8, P["f_max"], 200)
for p in (port1, port2):
    p.CalcPort(sim, f, ref_impedance=50)
s11 = port1.uf_ref / port1.uf_inc
s21 = port2.uf_ref / port1.uf_inc
np.savez(os.path.join(out, "s.npz"), f=f, s11=s11, s21=s21)
json.dump({"cells": nx * ny * nz, "mesh": [nx, ny, nz]}, open(os.path.join(out, "info.json"), "w"))
'''


def run(geom: ViaGeom, out_dir: str | Path, python: str | None = None, timeout: float = 7200) -> dict:
    """Simulasyonu calistirir; doner: f, S11, S21 ve hucre sayisi."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    script = out / "via_openems.py"
    script.write_text(SCRIPT)
    params = dict(asdict(geom), z_in=geom.z_in, z_plane=geom.z_plane, z_top=geom.z_top)
    py = python or os.environ.get("SIPI_OPENEMS_PYTHON") or "python3"
    env = dict(os.environ)
    if os.environ.get("SIPI_OPENEMS_LIB"):
        env["LD_LIBRARY_PATH"] = os.environ["SIPI_OPENEMS_LIB"] + os.pathsep + env.get("LD_LIBRARY_PATH", "")
    r = subprocess.run([py, str(script), json.dumps(params), str(out)], capture_output=True, text=True,
                       timeout=timeout, env=env)
    if r.returncode != 0 or not (out / "s.npz").exists():
        raise RuntimeError("openEMS via simulasyonu basarisiz:\n" + (r.stdout + r.stderr)[-3000:])
    d = np.load(out / "s.npz")
    info = json.loads((out / "info.json").read_text())
    return {"f": d["f"], "s11": d["s11"], "s21": d["s21"], **info}


def to_network(res: dict, name: str = "via_openems"):
    """Simetrik olmayan yapi; S22 ve S12 olcmedik, karsiliklilik (S12=S21) varsayilir,
    S22 icin S11 kullanilmaz: Touchstone'a sadece port1 uyarimi yazilir ve S22=nan."""
    import skrf as rf
    f = res["f"]
    s = np.zeros((len(f), 2, 2), dtype=complex)
    s[:, 0, 0] = res["s11"]; s[:, 1, 0] = res["s21"]; s[:, 0, 1] = res["s21"]; s[:, 1, 1] = np.nan
    return rf.Network(frequency=rf.Frequency.from_f(f, unit="Hz"), s=s, z0=50, name=name)


def fit_pi(res: dict, line1, line2, l0=0.5e-9, c0=0.15e-12, f_fit_max: float | None = None) -> dict:
    """openEMS S-parametrelerine [Lp1 - hat1 - pi(L, C/2, C/2) - hat2 - Lp2] modelini uydurur.

    FDTD'de hatlarin Z0 ve gecikmesi 2D cozumden birkac % sapabilir (sac iz, kaba ag);
    bu sapma via'ya yuklenmesin diye her hattin Z0 ve gecikme carpani da serbesttir.
    Port beslemelerinin seri endüktansi da (Lp1, Lp2) uydurulur. line1/line2: ngspice.Line.
    """
    from dataclasses import replace
    from scipy.optimize import least_squares
    from . import ngspice as ng
    f = res["f"]
    m = f <= (f_fit_max or f.max())
    f = f[m]; s11 = res["s11"][m]; s21 = res["s21"][m]

    def lines(x):
        out = []
        for ln, kz, kd in ((line1, x[4], x[5]), (line2, x[6], x[7])):
            # Z0 -> kz*Z0, gecikme -> kd*gecikme:  L -> kz*kd*L, C -> kd/kz*C
            out.append(replace(ln, l=ln.l * kz * kd, c=ln.c * kd / kz))
        return out

    def model(x):
        a, b = lines(x)
        el = [ng.ViaPi(l=x[2] * 1e-9, c1=0.0, c2=0.0), a,
              ng.ViaPi(l=x[0] * 1e-9, c1=x[1] * 1e-12 / 2, c2=x[1] * 1e-12 / 2), b,
              ng.ViaPi(l=x[3] * 1e-9, c1=0.0, c2=0.0)]
        return ng.s_params(el, f)

    def resid(x):
        S = model(x)
        d = np.concatenate([S[:, 0, 0] - s11, S[:, 1, 0] - s21])
        return np.concatenate([d.real, d.imag])

    x0 = [l0 * 1e9, c0 * 1e12, 0.05, 0.05, 1, 1, 1, 1]
    lb = [0, 0, 0, 0, 0.85, 0.9, 0.85, 0.9]
    ub = [5, 2, 1, 1, 1.15, 1.1, 1.15, 1.1]
    sol = least_squares(resid, x0, bounds=(lb, ub))
    S = model(sol.x)
    a, b = lines(sol.x)
    return {"l_via_nh": float(sol.x[0]), "c_via_pf": float(sol.x[1]), "l_port1_nh": float(sol.x[2]),
            "l_port2_nh": float(sol.x[3]), "z0_line1": a.z0, "z0_line2": b.z0,
            "delay_factor": (float(sol.x[5]), float(sol.x[7])),
            "rms_err": float(np.sqrt(np.mean(np.abs(np.concatenate([S[:, 0, 0] - s11, S[:, 1, 0] - s21])) ** 2)))}
