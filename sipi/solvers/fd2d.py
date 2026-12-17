"""2D elektrostatik alan cozucu (quasi-TEM), sonlu farklar, kademeli izgara.

Kesit kutusu topraklidir; alt (ve stripline icin ust) referans duzlemi kutunun
kenaridir. Her iletken sirayla 1 V yapilip Laplace denklemi
div(eps grad V) = 0 cozulur; iletkenlerdeki yuk Gauss yasasiyla toplanir ve
Maxwell kapasitans matrisi [C] elde edilir. Ayni islem hava ile tekrarlanir:
[L] = mu0*eps0*[C0]^-1. Buradan Z0, eps_eff, tek/cift mod empedansi ve
kuplaj (crosstalk) katsayilari cikar.

Kesin sonuclar icin ag inceltmesine bakin (refine parametresi; analiz 8 kullanir).
Lehim maskesi microstrip_section(sm_t=...) ile eklenir. Iz kenar egimi (trapez) yok.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

EPS0 = 8.8541878128e-12
MU0 = 1.25663706212e-6
C0 = 299792458.0


@dataclass
class Rect:
    x0: float
    x1: float
    y0: float
    y1: float


@dataclass
class CrossSection:
    """Kesit tanimi (mm). Dielektrik bantlari alttan uste: (y0, y1, er)."""
    width: float
    height: float
    bands: list[tuple[float, float, float]]
    conductors: list[Rect]
    key_x: list[float] = field(default_factory=list)
    key_y: list[float] = field(default_factory=list)
    blocks: list[tuple[Rect, float]] = field(default_factory=list)   # bantlarin ustune yazilan dikdortgen dielektrikler


@dataclass
class FieldResult:
    c: np.ndarray          # Maxwell kapasitans matrisi, F/m
    l: np.ndarray          # enduktans matrisi, H/m
    nodes: int

    @property
    def z0(self) -> float:
        return float(np.sqrt(self.l[0, 0] / self.c[0, 0]))

    @property
    def eps_eff(self) -> float:
        return float(self.l[0, 0] * self.c[0, 0] / (MU0 * EPS0))

    # ---- iki iletkenli (simetrik) hat icin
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
    def eps_odd(self) -> float:
        """Tek (diferansiyel) mod etkin dielektrik sabiti; diferansiyel gecikme bununla hesaplanir."""
        return float((self.l[0, 0] - self.l[0, 1]) * (self.c[0, 0] - self.c[0, 1]) / (MU0 * EPS0))

    @property
    def eps_even(self) -> float:
        return float((self.l[0, 0] + self.l[0, 1]) * (self.c[0, 0] + self.c[0, 1]) / (MU0 * EPS0))

    @property
    def next_coeff(self) -> float:
        """Geri (near-end) kuplaj katsayisi Kb = (Lm/L + Cm/C)/4."""
        lm_l = self.l[0, 1] / self.l[0, 0]
        cm_c = -self.c[0, 1] / self.c[0, 0]
        return float(0.25 * (lm_l + cm_c))

    @property
    def fext_factor(self) -> float:
        """Ileri kuplaj faktoru (Cm/C - Lm/L)/2. Stripline'da ~0, microstrip'te negatif."""
        lm_l = self.l[0, 1] / self.l[0, 0]
        cm_c = -self.c[0, 1] / self.c[0, 0]
        return float(0.5 * (cm_c - lm_l))


# --------------------------------------------------------------------------- izgara
def _graded(a: float, b: float, fine: float, coarse: float, ratio: float) -> list[float]:
    """[a, b] araligini iki uctan ince baslayip ortaya dogru buyuyen adimlarla boler."""
    length = b - a
    if length <= fine * 1.5:
        return [a, b]
    left, right = [a], [b]
    step = fine
    while True:
        nl, nr = left[-1] + step, right[-1] - step
        if nl >= nr - 0.5 * step:
            break
        left.append(nl)
        right.append(nr)
        step = min(step * ratio, coarse)
    mid = (left[-1] + right[-1]) / 2.0
    if right[-1] - left[-1] > step:
        left.append(mid)
    return left + right[::-1]


def _lines(keys: list[float], fine: float, coarse: float, ratio: float = 1.25) -> np.ndarray:
    keys = sorted(set(round(k, 9) for k in keys))
    out: list[float] = []
    for a, b in zip(keys[:-1], keys[1:]):
        seg = _graded(a, b, fine, coarse, ratio)
        out.extend(seg[:-1])
    out.append(keys[-1])
    return np.array(out)


# --------------------------------------------------------------------------- cozucu
def _solve(xs: CrossSection, X: np.ndarray, Y: np.ndarray, use_dielectric: bool) -> np.ndarray:
    nx, ny = len(X), len(Y)
    xc = 0.5 * (X[:-1] + X[1:])
    yc = 0.5 * (Y[:-1] + Y[1:])
    eps_cell = np.ones((ny - 1, nx - 1))
    if use_dielectric:
        for y0, y1, er in xs.bands:
            rows = (yc >= y0) & (yc < y1)
            eps_cell[rows, :] = er
        for r, er in xs.blocks:
            eps_cell[np.ix_((yc >= r.y0) & (yc < r.y1), (xc >= r.x0) & (xc < r.x1))] = er

    epsP = np.zeros((ny + 1, nx + 1))
    epsP[1:ny, 1:nx] = eps_cell
    dx, dy = np.diff(X), np.diff(Y)
    dxP = np.zeros(nx + 1); dxP[1:nx] = dx
    dyP = np.zeros(ny + 1); dyP[1:ny] = dy

    jj, ii = np.meshgrid(np.arange(ny), np.arange(nx - 1), indexing="ij")
    gH = (epsP[jj, ii + 1] * dyP[jj] + epsP[jj + 1, ii + 1] * dyP[jj + 1]) / (2.0 * dx[ii])
    jj2, ii2 = np.meshgrid(np.arange(ny - 1), np.arange(nx), indexing="ij")
    gV = (epsP[jj2 + 1, ii2] * dxP[ii2] + epsP[jj2 + 1, ii2 + 1] * dxP[ii2 + 1]) / (2.0 * dy[jj2])

    idx = np.arange(nx * ny).reshape(ny, nx)
    p = np.concatenate([idx[:, :-1].ravel(), idx[:-1, :].ravel()])
    q = np.concatenate([idx[:, 1:].ravel(), idx[1:, :].ravel()])
    g = np.concatenate([gH.ravel(), gV.ravel()])
    n = nx * ny
    L = sp.coo_matrix(
        (np.concatenate([g, g, -g, -g]), (np.concatenate([p, q, p, q]), np.concatenate([p, q, q, p]))),
        shape=(n, n)).tocsr()

    # Sabit dugumler: kutu kenarlari (0 V) ve iletkenler
    fixed = np.zeros((ny, nx), dtype=bool)
    fixed[0, :] = fixed[-1, :] = fixed[:, 0] = fixed[:, -1] = True
    tol = 1e-9
    cond_masks = []
    for r in xs.conductors:
        m = ((X[None, :] >= r.x0 - tol) & (X[None, :] <= r.x1 + tol)
             & (Y[:, None] >= r.y0 - tol) & (Y[:, None] <= r.y1 + tol))
        cond_masks.append(m.ravel())
        fixed |= m
    fixed = fixed.ravel()
    free = ~fixed
    L_ff = L[free][:, free].tocsc()
    L_fc = L[free][:, fixed]
    lu = spla.splu(L_ff)

    nc = len(xs.conductors)
    cmat = np.zeros((nc, nc))
    for k in range(nc):
        v = np.zeros(n)
        v[cond_masks[k]] = 1.0
        v[free] = lu.solve(-(L_fc @ v[fixed]))
        flux = L @ v
        for m_i in range(nc):
            cmat[m_i, k] = EPS0 * flux[cond_masks[m_i]].sum()
    return cmat


def solve(xs: CrossSection, refine: float = 1.0) -> FieldResult:
    t_min = min(min(r.x1 - r.x0, r.y1 - r.y0) for r in xs.conductors)
    fine = max(t_min / 3.0, 1e-4) / refine
    coarse = max(xs.width, xs.height) / 30.0
    keys_x = [0.0, xs.width] + xs.key_x + [v for r in xs.conductors for v in (r.x0, r.x1)]
    keys_y = [0.0, xs.height] + xs.key_y + [v for b in xs.bands for v in b[:2]] \
        + [v for r in xs.conductors for v in (r.y0, r.y1)]
    keys_y = [k for k in keys_y if 0.0 <= k <= xs.height]
    X = _lines(keys_x, fine, coarse) * 1e-3   # mm -> m (2D'de kapasite olcekten bagimsiz,
    Y = _lines(keys_y, fine, coarse) * 1e-3   # ama birimi tutarli tutuyoruz)
    xs_m = CrossSection(
        width=xs.width * 1e-3, height=xs.height * 1e-3,
        bands=[(a * 1e-3, b * 1e-3, e) for a, b, e in xs.bands],
        conductors=[Rect(r.x0 * 1e-3, r.x1 * 1e-3, r.y0 * 1e-3, r.y1 * 1e-3) for r in xs.conductors],
        blocks=[(Rect(r.x0 * 1e-3, r.x1 * 1e-3, r.y0 * 1e-3, r.y1 * 1e-3), e) for r, e in xs.blocks])
    c = _solve(xs_m, X, Y, use_dielectric=True)
    c0 = _solve(xs_m, X, Y, use_dielectric=False)
    lmat = MU0 * EPS0 * np.linalg.inv(c0)
    return FieldResult(c=c, l=lmat, nodes=len(X) * len(Y))


# --------------------------------------------------------------------------- kesit kuruculari
def microstrip_section(w: float, h: float, t: float, er: float,
                       s: float | None = None, sm_t: float = 0.0, sm_er: float = 3.5) -> CrossSection:
    """Tek (s=None) veya kenar kuplajli cift microstrip. s: kenar-kenar aralik.
    sm_t > 0 ise izi ve alttaki dielektriği sm_t kalinliginda saran lehim maskesi
    (izin ustunde ve yanlarinda ayni kalinlik, aradaki bosluk da sm_t kadar dolu)."""
    total_w = w if s is None else 2 * w + s
    margin = 20.0 * (h + t) + 3.0 * total_w
    air = 20.0 * (h + t) + 2.0 * total_w
    width = 2 * margin + total_w
    x0 = margin
    conds = [Rect(x0, x0 + w, h, h + t)]
    if s is not None:
        conds.append(Rect(x0 + w + s, x0 + 2 * w + s, h, h + t))
    bands = [(0.0, h, er)]
    blocks, kx, ky = [], [], []
    if sm_t > 0:
        bands.append((h, h + sm_t, sm_er))
        for r in conds:
            blocks.append((Rect(r.x0 - sm_t, r.x1 + sm_t, h, r.y1 + sm_t), sm_er))
            kx += [r.x0 - sm_t, r.x1 + sm_t]
        ky += [h + sm_t, h + t + sm_t]
    return CrossSection(width=width, height=h + t + air, bands=bands, conductors=conds,
                        key_x=kx, key_y=ky, blocks=blocks)


def stripline_section(w: float, h1: float, h2: float, t: float, er1: float, er2: float,
                      s: float | None = None) -> CrossSection:
    """Asimetrik stripline. h1: iz alti, h2: iz ustu dielektrik kalinligi."""
    total_w = w if s is None else 2 * w + s
    H = h1 + t + h2
    margin = 10.0 * H + 3.0 * total_w
    width = 2 * margin + total_w
    x0 = margin
    conds = [Rect(x0, x0 + w, h1, h1 + t)]
    if s is not None:
        conds.append(Rect(x0 + w + s, x0 + 2 * w + s, h1, h1 + t))
    # Iz kalinligi bolgesi ust prepreg ile dolu kabul edilir (tipik: iz prepreg'e gomulur)
    return CrossSection(width=width, height=H,
                        bands=[(0.0, h1, er1), (h1, H, er2)], conductors=conds)
