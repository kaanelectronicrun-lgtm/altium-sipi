"""openEMS (3D FDTD) adaptoru: 2D kesit sonuclarini tam dalga simulasyonla dogrular.

Bu modul kendi basina calisan bir Python betigi YAZAR. Betik yalnizca openEMS ve
CSXCAD Python modullerinin kurulu oldugu ortamda calisir (Windows'ta ayri
``.venv-ems``). sipi'nin kendisini gerektirmez.

Model
  - Duz, uniform bir hat (tek iz ya da kenar kuplajli cift), kalin iletkenli (PEC).
  - Microstrip: alt GND (PEC sinir), dielektrik, iz, ustte hava.
    Stripline: alt ve ust GND (PEC sinirlar), iki dielektrik bant; iz alt bandin
    ustune oturur ve ust bant izin cevresini doldurur (fd2d ile ayni varsayim).
  - Iki ucta PML: hat yansimasiz sonlanir.
  - Besleme: iz ile alt GND arasinda E alani kaynagi. Cift hatta iki iz ayni
    isaretle (cift mod, "even") ya da ters isaretle (tek mod, "odd") surulur.
  - Olcum: hattin ortasinda uc gerilim ve iki akim probu (openEMS MSLPort ile ayni
    yontem), ama akim probu kalin izin tum kesitini cevreler. Buradan
        beta = sqrt(-dE*dH / (E*H)),  Z = sqrt(E*dE / (H*dH)),  eps_eff = (beta/k0)^2
    hesaplanir. Bu karakteristik empedanstir, sonlandirmadan bagimsizdir.
  - Kayipsiz (fd2d ile karsilastirma icin). Sonuc, f_eval bandindaki medyandir.

Cikti: betik sonucu JSON olarak stdout'a ve ``result_<etiket>.json``'a yazar.
"""
from __future__ import annotations

import json
from pathlib import Path

TEMPLATE = r'''"""altium-sipi tarafindan uretildi: openEMS 3D hat dogrulamasi.
@@DESC@@
Calistirma:  python @@FNAME@@      (openEMS + CSXCAD Python modulleri gerekli)
"""
import json, os, sys, tempfile, time
import numpy as np
from CSXCAD import ContinuousStructure
from openEMS import openEMS
from openEMS.ports import UI_data

P = json.loads(r"""@@PARAMS@@""")
C0 = 299792458.0
um = 1e-6

kind, mode = P["kind"], P["mode"]
w, t, h1, er1 = P["w_um"], P["t_um"], P["h1_um"], P["er1"]
h2, er2, s = P["h2_um"], P["er2"], P["s_um"]
sm, sm_er = P.get("sm_um", 0.0), P.get("sm_er", 3.5)   # lehim maskesi (yalniz microstrip)
L = P["len_um"]
f_max = P["f_max"]
sim_path = P.get("sim_path") or os.path.join(tempfile.gettempdir(), "sipi_ems_" + P["tag"])

coupled = s is not None
if coupled:
    strips = [(-s / 2 - w, -s / 2), (s / 2, s / 2 + w)]
    weights = [1.0, 1.0 if mode == "even" else -1.0]
else:
    strips = [(-w / 2, w / 2)]
    weights = [1.0]
H = h1 + t + h2 if kind == "stripline" else None
half = (strips[-1][1] - strips[0][0]) / 2
if kind == "stripline":
    Y = half + 6 * H
    Z = H
else:
    Y = half + 12 * (h1 + t)
    Z = h1 + t + 12 * (h1 + t)

# ---------------------------------------------------------------- mesh
fine = P["fine_um"]
csx = ContinuousStructure()
mesh = csx.GetGrid()
mesh.SetDeltaUnit(um)

dx = P["dx_um"]
mesh.AddLine("x", np.arange(-L / 2, L / 2 + dx / 2, dx))

ys = [-Y, Y]
for y0, y1 in strips:
    ys += list(np.linspace(y0, y1, max(4, int(round((y1 - y0) / fine)) + 1)))
    ys += [y0 - fine, y1 + fine]
    if sm > 0:
        ys += [y0 - sm, y1 + sm]
mesh.AddLine("y", ys)
mesh.SmoothMeshLines("y", P["coarse_um"], 1.3)

nz_d = P["cells_per_dielectric"]
zs = list(np.linspace(0, h1, nz_d + 1)) + list(np.linspace(h1, h1 + t, max(2, int(round(t / fine))) + 1))
if kind == "stripline":
    zs += list(np.linspace(h1 + t, H, nz_d + 1))
else:
    zs += [h1 + t + fine, Z]
    if sm > 0:
        zs += [h1 + sm, h1 + t + sm, h1 + t + sm + fine]
mesh.AddLine("z", zs)
mesh.SmoothMeshLines("z", P["coarse_um"], 1.3)

# ---------------------------------------------------------------- malzemeler
d1 = csx.AddMaterial("diel1", epsilon=er1)
d1.AddBox([-L / 2, -Y, 0], [L / 2, Y, h1], priority=1)
if kind == "stripline":
    d2 = csx.AddMaterial("diel2", epsilon=er2)
    d2.AddBox([-L / 2, -Y, h1], [L / 2, Y, H], priority=1)
if sm > 0 and kind == "microstrip":
    msk = csx.AddMaterial("soldermask", epsilon=sm_er)
    msk.AddBox([-L / 2, -Y, h1], [L / 2, Y, h1 + sm], priority=2)
    for y0, y1 in strips:
        msk.AddBox([-L / 2, y0 - sm, h1], [L / 2, y1 + sm, h1 + t + sm], priority=2)
pec = csx.AddMetal("strip")
for y0, y1 in strips:
    pec.AddBox([-L / 2, y0, h1], [L / 2, y1, h1 + t], priority=10)

# ---------------------------------------------------------------- besleme ve problar
xl = mesh.GetLines("x")
i_feed = int(np.argmin(np.abs(xl - (-L / 2 + 0.2 * L))))
for n, ((y0, y1), wt) in enumerate(zip(strips, weights)):
    exc = csx.AddExcitation("exc%d" % n, exc_type=0, exc_val=[0, 0, -wt])
    exc.AddBox([xl[i_feed], y0, 0], [xl[i_feed], y1, h1], priority=5)
    if kind == "stripline":
        # Ustte de ters yonlu kaynak: yalniz alttan beslemek duzlemler arasi
        # paralel-plaka dalgasi uyarir ve olcumu bozar (eps_eff ~%3 yuksek cikar).
        exc2 = csx.AddExcitation("exu%d" % n, exc_type=0, exc_val=[0, 0, wt])
        exc2.AddBox([xl[i_feed], y0, h1 + t], [xl[i_feed], y1, H], priority=5)

# Iki olcum duzlemi (A, B). Her duzlemde gerilim (GND -> iz ortasi) ve akim
# (kalin izin tum kesitini saran kutu). Hattin uclarindan gelen yansimalar
# iki duzlem yontemiyle (U, I) iki noktada) tamamen ayiklanir.
y0, y1 = strips[0]
yl = mesh.GetLines("y")
yc = yl[int(np.argmin(np.abs(yl - 0.5 * (y0 + y1))))]
planes = []
for k, frac in enumerate(P["planes_frac"]):
    i_x = int(np.argmin(np.abs(xl - frac * L / 2)))
    xp = xl[i_x]
    un = "u%d" % k
    pr = csx.AddProbe(un, p_type=0)
    pr.AddBox([xp, yc, 0], [xp, yc, h1])
    ins = []
    for j, xi in enumerate([0.5 * (xl[i_x - 1] + xp), 0.5 * (xp + xl[i_x + 1])]):
        nm = "i%d_%d" % (k, j)
        pr = csx.AddProbe(nm, p_type=1, weight=1, norm_dir=0)
        pr.AddBox([xi, y0, h1], [xi, y1, h1 + t])     # kalin izin tum kesiti
        ins.append(nm)
    planes.append((xp, un, ins))

# ---------------------------------------------------------------- simulasyon
fdtd = openEMS(NrTS=P["max_steps"], EndCriteria=P["end_criteria"])
fdtd.SetGaussExcite(f_max / 2, f_max / 2)
bc = ["PML_8", "PML_8", P["side_bc"], P["side_bc"], "PEC", "PEC" if kind == "stripline" else "MUR"]
fdtd.SetBoundaryCond(bc)
fdtd.SetCSX(csx)
t0 = time.time()
fdtd.Run(sim_path, cleanup=True, verbose=0, numThreads=P["threads"])
elapsed = time.time() - t0

# ---------------------------------------------------------------- son isleme
f = np.linspace(P["f_eval"][0], P["f_eval"][1], 21)
UI = []
for xp, un, ins in planes:
    u = UI_data([un], sim_path, f).ui_f_val[0]
    i = UI_data(ins, sim_path, f).ui_f_val
    UI.append((u, 0.5 * (i[0] + i[1])))
(U1, I1), (U2, I2) = UI
D = abs(planes[1][0] - planes[0][0]) * um
# U = A e^-gx + B e^gx, I = (A e^-gx - B e^gx)/Z  ->  cosh(gD) ve Z^2 kapali bicimde
ch = (U1 * I1 + U2 * I2) / (U1 * I2 + U2 * I1)
gD = np.arccosh(ch.astype(complex))
beta = np.abs(np.imag(gD)) / D
Zc = np.sqrt(U1 * (U1 * ch - U2) / (I1 * (I1 * ch - I2)))
Zc = np.where(np.real(Zc) < 0, -Zc, Zc)
k0 = 2 * np.pi * f / C0
eeff = (beta / k0) ** 2

cells = len(mesh.GetLines("x")) * len(mesh.GetLines("y")) * len(mesh.GetLines("z"))
res = {
    "tag": P["tag"], "kind": kind, "mode": mode,
    "z": float(np.median(np.real(Zc))), "eps_eff": float(np.median(eeff)),
    "z_spread_pct": float(100 * (np.max(np.real(Zc)) - np.min(np.real(Zc))) / np.median(np.real(Zc))),
    "f_eval_ghz": [P["f_eval"][0] / 1e9, P["f_eval"][1] / 1e9],
    "z_vs_f": [[float(a / 1e9), float(np.real(b)), float(c)] for a, b, c in zip(f, Zc, eeff)],
    "cells": cells, "seconds": round(elapsed, 1),
    "mesh": {"dx_um": dx, "fine_um": fine, "coarse_um": P["coarse_um"],
             "cells_per_dielectric": nz_d, "len_um": L, "f_max_ghz": f_max / 1e9},
}
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "result_%s.json" % P["tag"])
with open(out, "w") as fh:
    json.dump(res, fh, indent=1)
print(json.dumps(res))
'''

DEFAULTS = {
    "f_max_ghz": 10.0,         # Gauss darbesi 0-10 GHz
    "f_eval_ghz": (1.0, 3.0),  # quasi-TEM bolgesi; fd2d (statik) ile karsilastirilir
    "fine_um": 10.0,           # iz cevresindeki en kucuk hucre
    "coarse_um": 150.0,        # izden uzakta en buyuk hucre
    "dx_um": 100.0,            # yayilma yonunde hucre
    "cells_per_dielectric": 16,
    "len_mm": 12.0,
    "planes_frac": (-0.2, 0.5),   # olcum duzlemleri, hat yari boyuna oranla (besleme -0.6)
    "side_bc": "MUR",
    "end_criteria": 1e-4,      # -40 dB enerji
    "max_steps": 300000,
}


def line_params(kind: str, w: float, t: float, h1: float, er1: float, h2: float = 0.0,
                er2: float = 1.0, s: float | None = None, mode: str = "single", tag: str = "line",
                threads: int = 0, sim_path: str | None = None, sm_t: float = 0.0, sm_er: float = 3.5,
                **over) -> dict:
    """Olculer mm. mode: 'single' (tek iz), 'even' ya da 'odd' (cift hat)."""
    if (s is None) != (mode == "single"):
        raise ValueError("tek iz icin mode='single', cift hat icin s ve mode='even'/'odd' verin")
    d = {**DEFAULTS, **over}
    fine = min(d["fine_um"], w * 1000 / 8, t * 1000 / 2 if t > 0 else d["fine_um"])
    if s is not None:
        fine = min(fine, s * 1000 / 6)
    return {
        "tag": tag, "kind": kind, "mode": mode,
        "w_um": w * 1000, "t_um": t * 1000, "h1_um": h1 * 1000, "er1": er1,
        "h2_um": h2 * 1000, "er2": er2, "s_um": None if s is None else s * 1000,
        "sm_um": sm_t * 1000 if kind == "microstrip" else 0.0, "sm_er": sm_er,
        "len_um": d["len_mm"] * 1000, "f_max": d["f_max_ghz"] * 1e9,
        "f_eval": [d["f_eval_ghz"][0] * 1e9, d["f_eval_ghz"][1] * 1e9],
        "fine_um": round(fine, 3), "coarse_um": d["coarse_um"], "dx_um": d["dx_um"],
        "cells_per_dielectric": d["cells_per_dielectric"], "planes_frac": list(d["planes_frac"]),
        "side_bc": d["side_bc"],
        "end_criteria": d["end_criteria"], "max_steps": d["max_steps"],
        "threads": threads, "sim_path": sim_path,
    }


def write_line_script(path: Path, params: dict, desc: str = "") -> Path:
    path = Path(path)
    text = (TEMPLATE.replace("@@DESC@@", desc or params["tag"]).replace("@@FNAME@@", path.name)
            .replace("@@PARAMS@@", json.dumps(params, indent=1)))
    path.write_text(text, encoding="utf-8")
    return path


def write_msl_script(path: Path, w: float, h: float, t: float, er: float, tan_d: float,
                     length: float, f_max_ghz: float) -> Path:
    """Geriye uyumluluk: tek microstrip betigi (tan_d kullanilmaz, model kayipsizdir)."""
    p = line_params("microstrip", w, t, h, er, tag="msl", len_mm=length, f_max_ghz=f_max_ghz)
    return write_line_script(path, p, desc=f"microstrip w={w} h={h} t={t} er={er}")


# ------------------------------------------------------------------ mod sonuclarindan L, C
def coupled_from_modes(z_even: float, ee_even: float, z_odd: float, ee_odd: float) -> dict:
    """Cift/tek mod empedans ve eps_eff'ten simetrik cift hattin L ve C matrisleri,
    Zdiff ve kuplaj katsayilari (fd2d.FieldResult ile ayni tanimlar)."""
    c0 = 299792458.0
    le, lo = z_even * ee_even ** 0.5 / c0, z_odd * ee_odd ** 0.5 / c0
    ce, co = ee_even ** 0.5 / (c0 * z_even), ee_odd ** 0.5 / (c0 * z_odd)
    l11, l12 = (le + lo) / 2, (le - lo) / 2
    c11, cm = (ce + co) / 2, (co - ce) / 2          # c11 = toplam oz kapasitans, cm = karsilikli
    lm_l, cm_c = l12 / l11, cm / c11
    return {"z_diff": 2 * z_odd, "z_odd": z_odd, "z_even": z_even,
            "next_coeff": 0.25 * (lm_l + cm_c), "fext_factor": 0.5 * (cm_c - lm_l)}
