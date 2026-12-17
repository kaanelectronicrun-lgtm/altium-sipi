"""FasterCap (FastFieldSolvers) adaptoru: 2D sinir elemanlari ile kapasitans matrisi.

fd2d.py'nin sonlu farklar cozumune bagimsiz bir capraz kontrol saglar. Ayni kesiti
(microstrip ya da stripline, tek iz ya da kenar kuplajli cift) FasterCap'in 2D giris
bicimine cevirir, iki kez cozer:
  - dielektriklerle      -> [C]
  - tum er=1 (hava)       -> [C0] -> [L] = mu0*eps0*[C0]^-1
ve fd2d.FieldResult ile ayni nesneyi dondurur; boylece Z0, eps_eff, Zdiff, NEXT
ve FEXT ayni formullerle hesaplanir.

Model
  - Referans duzlem(ler)i sonlu genislikte (Wg) bakir seritlerdir; kesit genisligi
    tipik olarak 60*h + 10*iz genisligi. 2D'de sonsuz uzaktaki referansla kalan
    kucuk kacak ihmal edilir.
  - Alttas (microstrip) ya da dielektrik bantlar (stripline) duzlemle ayni genislikte.
  - Iz dikdortgen kesitli, kalinligi t. Stripline'da iz alt bandin ustune oturur
    ve ust bant izin cevresini doldurur (fd2d ile ayni varsayim).
  - Lehim maskesi yok (fd2d ile ayni).

Birimler: giris geometrisi metre, FasterCap ciktisi F/m.
"""
from __future__ import annotations

import json
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import extools

EPS0 = 8.8541878128e-12
MU0 = 1.25663706212e-6


@dataclass
class CapResult:
    """fd2d.FieldResult ile ayni arayuz."""
    c: np.ndarray
    l: np.ndarray
    nodes: int = 0          # FasterCap'te panel sayisi
    log: str = ""

    @property
    def z0(self) -> float:
        return float(np.sqrt(self.l[0, 0] / self.c[0, 0]))

    @property
    def eps_eff(self) -> float:
        return float(self.l[0, 0] * self.c[0, 0] / (MU0 * EPS0))

    @property
    def z_odd(self) -> float:
        return float(np.sqrt((self.l[0, 0] - self.l[0, 1]) / (self.c[0, 0] - self.c[0, 1])))

    @property
    def z_even(self) -> float:
        return float(np.sqrt((self.l[0, 0] + self.l[0, 1]) / (self.c[0, 0] + self.c[0, 1])))

    @property
    def z_diff(self) -> float:
        return 2.0 * self.z_odd

    @property
    def next_coeff(self) -> float:
        lm_l = self.l[0, 1] / self.l[0, 0]
        cm_c = -self.c[0, 1] / self.c[0, 0]
        return float(0.25 * (lm_l + cm_c))

    @property
    def fext_factor(self) -> float:
        lm_l = self.l[0, 1] / self.l[0, 0]
        cm_c = -self.c[0, 1] / self.c[0, 0]
        return float(0.5 * (cm_c - lm_l))


# --------------------------------------------------------------------------- geometri
def _seg(name: str, x1, y1, x2, y2, n: int = 1) -> list[str]:
    xs = np.linspace(x1, x2, n + 1)
    ys = np.linspace(y1, y2, n + 1)
    return [f"S {name} {xs[i]:.9e} {ys[i]:.9e} {xs[i + 1]:.9e} {ys[i + 1]:.9e}" for i in range(n)]


def _hline_parts(x0: float, x1: float, holes: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """[x0, x1] araligindan iz izdusumlerini cikarir."""
    parts, cur = [], x0
    for a, b in sorted(holes):
        if a > cur:
            parts.append((cur, a))
        cur = max(cur, b)
    if cur < x1:
        parts.append((cur, x1))
    return parts


def _strips(w: float, s: float | None) -> list[tuple[float, float]]:
    if s is None:
        return [(-w / 2, w / 2)]
    return [(-s / 2 - w, -s / 2), (s / 2, s / 2 + w)]


def build_input(kind: str, w: float, t: float, h1: float, er1: float,
                h2: float = 0.0, er2: float = 1.0, s: float | None = None,
                vacuum: bool = False, plane_factor: float = 30.0) -> str:
    """FasterCap 2D tek dosya girdisi (metre). Uzunluklar mm olarak verilir."""
    mm = 1e-3
    w, t, h1, h2 = w * mm, t * mm, h1 * mm, h2 * mm
    s = None if s is None else s * mm
    if vacuum:
        er1 = er2 = 1.0
    strips = _strips(w, s)
    span = strips[-1][1] - strips[0][0]
    H = h1 if kind == "microstrip" else h1 + t + h2
    Wg = 2 * plane_factor * H + 5 * span
    X0, X1 = -Wg / 2, Wg / 2
    tg = max(t, 0.017e-3)
    nseg = 1   # on bolme yok: FasterCap kendisi inceltir (on bolunmus esdogrusal paneller cokme yapiyor)

    files: dict[str, list[str]] = {}
    # FasterCap 2D'de SON iletken referanstir (matris N-1 boyutlu basilir): duzlemler en sona
    main: list[str] = []
    gnd: list[str] = []

    # ---- referans duzlem(ler)i. Her duzlem ayri iletken olmali: ayrik iki parcayi tek
    # iletkende birlestirmek FasterCap 2D'de NaN uretiyor. Alt duzlem (gb) en sonda: referans.
    files["gb_in"] = _seg("gb", X0, 0, X1, 0)
    files["gb_out"] = (_seg("gb", X1, 0, X1, -tg) + _seg("gb", X1, -tg, X0, -tg)
                       + _seg("gb", X0, -tg, X0, 0))
    if kind == "stripline":
        files["gt_in"] = _seg("gt", X1, H, X0, H)
        files["gt_out"] = (_seg("gt", X0, H, X0, H + tg) + _seg("gt", X0, H + tg, X1, H + tg)
                           + _seg("gt", X1, H + tg, X1, H))
        gnd.append(f"C gt_in {er2:.6g} 0 0 +")
        gnd.append(f"C gt_out {er2:.6g} 0 0")
    gnd.append(f"C gb_in {er1:.6g} 0 0 +")
    gnd.append(f"C gb_out {1.0 if kind == 'microstrip' else er1:.6g} 0 0")

    # ---- izler (y in [h1, h1+t])
    top_er = 1.0 if kind == "microstrip" else er2
    for i, (a, b) in enumerate(strips):
        nm = f"s{i + 1}"
        files[f"{nm}_bot"] = _seg(nm, b, h1, a, h1)
        files[f"{nm}_rest"] = (_seg(nm, a, h1, a, h1 + t) + _seg(nm, a, h1 + t, b, h1 + t)
                               + _seg(nm, b, h1 + t, b, h1))
        main.append(f"C {nm}_bot {er1:.6g} 0 0 +")
        main.append(f"C {nm}_rest {top_er:.6g} 0 0")

    # ---- dielektrik arayuzleri. Yan kapaklar (duzlem kenarindaki dikey arayuzler) konmaz:
    # kesit 2*plane_factor*H genisliginde oldugu icin oradaki alan ihmal edilir, yan
    # paneller ise FasterCap'in inceltmesini cok yavaslatiyor (stripline'da 60 s+).
    if kind == "microstrip":
        if er1 != 1.0:
            files["d_top"] = [l for a, b in _hline_parts(X0, X1, strips) for l in _seg("d", a, h1, b, h1)]
            main.append(f"D d_top 1 {er1:.6g} 0 0 0 {2 * H + t:.9e}")
    elif er1 != er2:
        files["d_mid"] = [l for a, b in _hline_parts(X0, X1, strips) for l in _seg("d", a, h1, b, h1)]
        main.append(f"D d_mid {er2:.6g} {er1:.6g} 0 0 0 {H - 1e-9:.9e}")

    out = ["* 2D - sipi fastercap kesiti"] + main + gnd + ["End"]
    for name, lines in files.items():
        out += [f"File {name}", f"* {name}"] + lines + ["End"]
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------- cikti
_MAT_RE = re.compile(r"Capacitance matrix is:\s*\n\s*Dimension\s+(\d+)\s*x\s*(\d+)\s*\n", re.I)


def parse_matrix(text: str) -> tuple[list[str], np.ndarray]:
    """Ciktidaki SON kapasitans matrisini (en ince ag) okur."""
    ms = list(_MAT_RE.finditer(text))
    if not ms:
        raise RuntimeError("FasterCap ciktisinda kapasitans matrisi yok:\n" + text[-2000:])
    m = ms[-1]
    n = int(m.group(1))
    lines = text[m.end():].splitlines()[:n]
    names, rows = [], []
    for ln in lines:
        parts = ln.split()
        names.append(parts[0])
        rows.append([float(v) for v in parts[1:1 + n]])
    return names, np.array(rows)


def _cond(name: str) -> str:
    # FasterCap adlari "g<grup>_<ad>" bicimindedir
    return name.split("_", 1)[1] if re.match(r"^g\d+_", name) else name


def _signal_submatrix(names: list[str], m: np.ndarray) -> np.ndarray:
    conds = [_cond(n) for n in names]
    sig = sorted([i for i, c in enumerate(conds) if c.startswith("s")], key=lambda i: conds[i])
    return m[np.ix_(sig, sig)]


def run_lst(text: str, accuracy: float = 0.003, workdir: str | Path | None = None,
            timeout: float = 600.0) -> tuple[list[str], np.ndarray, str]:
    """Tek kosu: FasterCap -a<accuracy> -b. Doner: (adlar, matris, log)."""
    exe = extools.require("fastercap")
    with tempfile.TemporaryDirectory(prefix="sipi_fc_", dir=workdir) as d:
        p = Path(d) / "xs.lst"
        p.write_text(text)
        r = extools.run([exe, p.name, f"-a{accuracy}", "-b"], cwd=d, timeout=timeout)
        log = r.stdout + r.stderr
        names, m = parse_matrix(log)
    return names, m, log


ACCURACY_LADDER = (0.01, 0.005, 0.003, 0.002)
STEP_TIMEOUT_S = 30.0   # tek kosu ust siniri; FasterCap bazen ince dogrulukta bellek/sure patlatiyor


def run_converged(text: str, budget_s: float = 120.0, rel_tol: float = 0.002,
                  workdir: str | Path | None = None) -> tuple[list[str], np.ndarray, dict]:
    """FasterCap'in -a otomatik inceltmesi gevsek dogrulukta erken durabiliyor (ornegin
    stripline'da -a0.01 kapasitansi yari degerde birakti). Bu yuzden dogrulugu adim adim
    sikilastirip ardisik iki sonuc rel_tol icinde uyusunca durur; sure butcesi biterse
    son tamamlanan sonucu kullanir. Doner: (adlar, matris, {accuracy, change, converged})."""
    import time
    t0 = time.perf_counter()
    prev = None
    best: tuple[list[str], np.ndarray] | None = None
    info = {"accuracy": None, "change": None, "converged": False}
    for acc in ACCURACY_LADDER:
        left = budget_s - (time.perf_counter() - t0)
        if left <= 1.0 and best is not None:
            break
        try:
            names, m, _ = run_lst(text, acc, workdir, timeout=max(min(left, STEP_TIMEOUT_S), 5.0))
        except Exception:   # zaman asimi ya da cokme: eldeki en iyi sonuc
            if best is None:
                if acc == ACCURACY_LADDER[0]:   # ilk adimda nadiren takiliyor: bir kez daha dene
                    names, m, _ = run_lst(text, acc, workdir, timeout=STEP_TIMEOUT_S)
                else:
                    raise
            else:
                break
        best = (names, m)
        info["accuracy"] = acc
        if prev is not None and prev.shape == m.shape:
            d = float(np.max(np.abs(np.diag(m) - np.diag(prev)) / np.abs(np.diag(m))))
            info["change"] = d
            if d < rel_tol:
                info["converged"] = True
                break
        prev = m
    return best[0], best[1], info


def solve(kind: str, w: float, t: float, h1: float, er1: float, h2: float = 0.0,
          er2: float = 1.0, s: float | None = None, budget_s: float = 120.0) -> CapResult:
    """Kesiti FasterCap ile cozer (uzunluklar mm). Doner: CapResult (F/m, H/m)."""
    n0, c0, i0 = run_converged(build_input(kind, w, t, h1, er1, h2, er2, s, vacuum=True), budget_s)
    c0s = _signal_submatrix(n0, c0)
    if kind == "stripline" and er1 == er2:
        cs, i1 = er1 * c0s, {"homogeneous": True}   # homojen dolgu: [C] = er*[C0] tam olarak
    else:
        n1, c, i1 = run_converged(build_input(kind, w, t, h1, er1, h2, er2, s), budget_s)
        cs = _signal_submatrix(n1, c)
    # Maxwell matrisini simetrik yap (BEM kucuk asimetri birakir)
    cs = 0.5 * (cs + cs.T)
    c0s = 0.5 * (c0s + c0s.T)
    lmat = MU0 * EPS0 * np.linalg.inv(c0s)
    return CapResult(c=cs, l=lmat, log=json.dumps({"dielectric": i1, "vacuum": i0}))


def solve_job(job: dict, budget_s: float = 120.0) -> dict:
    """controller.run_xs ile ayni is sozlugunu (kind, w, t, h1, er1, h2, er2, s) cozer."""
    r = solve(job["kind"], job["w"], job["t"], job["h1"], job["er1"], job.get("h2", 0.0),
              job.get("er2", 1.0), job.get("s"), budget_s=budget_s)
    out = {"z0": r.z0, "eps_eff": r.eps_eff, "convergence": json.loads(r.log), "c_pf_per_m": (r.c * 1e12).round(4).tolist(),
           "l_nh_per_m": (r.l * 1e9).round(4).tolist()}
    if job.get("s") is not None:
        out.update(z_odd=r.z_odd, z_even=r.z_even, z_diff=r.z_diff,
                   next_coeff=r.next_coeff, fext_factor=r.fext_factor)
    return out
