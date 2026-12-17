"""FasterCap 3D: via pad/namlu ve antipad'li duzlemler icin kapasitans.

Geometri mm girer, FasterCap'e metre yazilir. Dielektrik homojen kabul edilir (gecisin
icinden gectigi katmanlarin kalinlik agirlikli er ortalamasi); yuzey padinin ustundeki
hava bu yuzden biraz fazla sayilir. Sonuc: via iletkeni ile toprak (tum duzlemler) arasi
kapasitans, pF.
"""
from __future__ import annotations

import math
import tempfile
from pathlib import Path

import numpy as np

from . import extools
from .fastercap import parse_matrix

M = 1e-3


def _q(name, pts):
    return "Q %s " % name + " ".join(f"{c * M:.9g}" for p in pts for c in p)


def _ring(r, n, z, x0=0.0, y0=0.0):
    return [(x0 + r * math.cos(2 * math.pi * k / n), y0 + r * math.sin(2 * math.pi * k / n), z) for k in range(n)]


def disc(name, r, z, n=16, nr=3):
    """Ici dolu daire: merkezde kucuk kare + halkalar (dejenere uclu panel yok)."""
    out = []
    radii = [r * (k + 1) / nr for k in range(nr)]
    inner = _ring(radii[0] * 0.5, n, z)
    # merkez: n-gen'i dortgenlere bol (merkez noktasi + iki komsu + bir sonraki)
    for k in range(0, n, 2):
        a, b, c = inner[k], inner[(k + 1) % n], inner[(k + 2) % n]
        out.append(_q(name, [(0, 0, z), a, b, c]))
    prev, rr = inner, radii
    for r_ in rr:
        cur = _ring(r_, n, z)
        for k in range(n):
            out.append(_q(name, [prev[k], prev[(k + 1) % n], cur[(k + 1) % n], cur[k]]))
        prev = cur
    return out


def tube(name, r, z0, z1, n=16, nz=4):
    out = []
    zs = np.linspace(z0, z1, nz + 1)
    for i in range(nz):
        a, b = _ring(r, n, zs[i]), _ring(r, n, zs[i + 1])
        for k in range(n):
            out.append(_q(name, [a[k], a[(k + 1) % n], b[(k + 1) % n], b[k]]))
    return out


def plane_with_hole(name, z, size, hole_r, n=16, nr=6):
    """Kare duzlem (kenar 'size'), merkezde hole_r yaricapli delik. hole_r=0 -> delik yok."""
    L = size / 2
    out = []
    if hole_r <= 0:
        k = 8
        xs = np.linspace(-L, L, k + 1)
        for i in range(k):
            for j in range(k):
                out.append(_q(name, [(xs[i], xs[j], z), (xs[i + 1], xs[j], z), (xs[i + 1], xs[j + 1], z), (xs[i], xs[j + 1], z)]))
        return out
    radii = hole_r * (L / hole_r) ** (np.arange(nr + 1) / nr)
    rings = []
    for idx, r in enumerate(radii):
        pts = []
        for k in range(n):
            a = 2 * math.pi * k / n + math.pi / n
            x, y = math.cos(a), math.sin(a)
            if idx == nr:      # dis halka kareye otursun
                s = L / max(abs(x), abs(y))
                pts.append((x * s, y * s, z))
            else:
                pts.append((x * r, y * r, z))
        rings.append(pts)
    for i in range(nr):
        a, b = rings[i], rings[i + 1]
        for k in range(n):
            out.append(_q(name, [a[k], a[(k + 1) % n], b[(k + 1) % n], b[k]]))
    return out


def via_cap_input(z_top, z_end, d_drill, pad, planes, er, size=3.0, plating=0.025):
    """planes: [(z, antipad_dia or 0)], via z_end..z_top. Iletkenler: via, gnd."""
    vr = d_drill / 2 + plating
    via = tube("v", vr, z_end, z_top) + disc("v", pad / 2, z_top) + disc("v", pad / 2, z_end)
    gnd = []
    for i, (z, ap) in enumerate(planes):
        gnd += plane_with_hole(f"g{i}", z, size, ap / 2 if ap else 0.0)
    main = [f"via kapasitansi 3D", f"C via.txt {er:g} 0 0 0", f"C gnd.txt {er:g} 0 0 0", "End",
            "File via.txt", "* via", *via, "End", "File gnd.txt", "* gnd", *gnd, "End"]
    return "\n".join(main) + "\n"


def via_capacitance_pf(accuracy=0.005, timeout=300, **kw) -> dict:
    exe = extools.require("fastercap")
    text = via_cap_input(**kw)
    with tempfile.TemporaryDirectory(prefix="sipi_fc3_") as d:
        (Path(d) / "via.lst").write_text(text)
        r = extools.run([exe, "via.lst", f"-a{accuracy}", "-b"], cwd=d, timeout=timeout)
        names, C = parse_matrix(r.stdout)
    i = [k for k, n in enumerate(names) if n.endswith("_v")][0]
    others = [k for k in range(len(names)) if k != i]
    per_plane = {names[k]: float(-C[i, k] * 1e12) for k in others}
    return {"c_via_gnd_pf": float(sum(per_plane.values())), "per_plane_pf": per_plane,
            "c_self_pf": float(C[i, i] * 1e12), "names": names}


def johnson_pad_pf(length_mm, pad_mm, antipad_mm, er):
    """H. Johnson: C = 1.41 er T D1 / (D2 - D1) pF, uzunluklar inc."""
    return 1.41 * er * (length_mm / 25.4) * pad_mm / (antipad_mm - pad_mm)
