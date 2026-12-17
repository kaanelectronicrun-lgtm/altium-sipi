"""Kapali form empedans formulleri (hizli tahmin).

- Microstrip: Hammerstad-Jensen (kalinlik duzeltmeli), Qucs/Wadell ile ayni form.
- Stripline: Cohn (sifir kalinlik, simetrik) + Wheeler genislik duzeltmesi;
  asimetrik durum iki simetrik hattin paralel birlesimiyle yaklasiklanir.

Bunlar ilk tahmin icindir. Kesin deger icin fd2d.py (2D alan cozucu) kullanilir.
"""
from __future__ import annotations

import math

from scipy.special import ellipk

ETA0 = 376.730313668  # serbest uzay empedansi (ohm)


def _coth(x: float) -> float:
    return 1.0 / math.tanh(x)


def _z01(u: float) -> float:
    f = 6.0 + (2.0 * math.pi - 6.0) * math.exp(-((30.666 / u) ** 0.7528))
    return ETA0 / (2.0 * math.pi) * math.log(f / u + math.sqrt(1.0 + 4.0 / u ** 2))


def _eeff0(u: float, er: float) -> float:
    a = 1.0 + math.log((u ** 4 + (u / 52.0) ** 2) / (u ** 4 + 0.432)) / 49.0 \
        + math.log(1.0 + (u / 18.1) ** 3) / 18.7
    b = 0.564 * ((er - 0.9) / (er + 3.0)) ** 0.053
    return (er + 1.0) / 2.0 + (er - 1.0) / 2.0 * (1.0 + 10.0 / u) ** (-a * b)


def microstrip(w: float, h: float, t: float, er: float) -> tuple[float, float]:
    """Hammerstad-Jensen. Doner: (Z0 [ohm], eps_eff)."""
    u = w / h
    if t > 0:
        tn = t / h
        du1 = tn / math.pi * math.log(1.0 + 4.0 * math.e / (tn * _coth(math.sqrt(6.517 * u)) ** 2))
        dur = 0.5 * (1.0 + 1.0 / math.cosh(math.sqrt(er - 1.0))) * du1
    else:
        du1 = dur = 0.0
    u1, ur = u + du1, u + dur
    ee = _eeff0(ur, er)
    z0 = _z01(ur) / math.sqrt(ee)
    eeff = ee * (_z01(u1) / _z01(ur)) ** 2
    return z0, eeff


def stripline_symmetric(w: float, b: float, t: float, er: float) -> float:
    """Cohn tam cozumu (t=0) + Wheeler etkin genislik duzeltmesi. b: duzlemler arasi."""
    w_eff = w
    if t > 0:
        # Kalin iz kenar alanlari icin yaklasik genislik artisi
        w_eff = w + t / math.pi * (1.0 + math.log(4.0 * math.pi * w / t)) if w > t else w + t
    k = 1.0 / math.cosh(math.pi * w_eff / (2.0 * b))
    m = k * k
    return ETA0 / (4.0 * math.sqrt(er)) * ellipk(m) / ellipk(1.0 - m)


def stripline(w: float, h1: float, h2: float, t: float, er: float) -> tuple[float, float]:
    """Asimetrik stripline. h1/h2: iz ile alt/ust duzlem arasi. Doner: (Z0, eps_eff=er)."""
    if abs(h1 - h2) < 1e-9:
        return stripline_symmetric(w, h1 + h2 + t, t, er), er
    za = stripline_symmetric(w, 2.0 * h1 + t, t, er)
    zb = stripline_symmetric(w, 2.0 * h2 + t, t, er)
    return 2.0 * za * zb / (za + zb), er


def edge_coupled_zdiff_ipc(z0: float, s: float, h: float, kind: str = "microstrip") -> float:
    """IPC-2141 yaklasimi; yalnizca kaba bir kontrol icin. s: kenar-kenar aralik."""
    if kind == "microstrip":
        return 2.0 * z0 * (1.0 - 0.48 * math.exp(-0.96 * s / h))
    return 2.0 * z0 * (1.0 - 0.347 * math.exp(-2.9 * s / h))


def stripline_coupled_zdiff(w: float, s: float, h1: float, h2: float, t: float, er: float) -> tuple[float, float]:
    """Kenar kuplajli stripline cifti: Cohn'un sifir kalinlik tam cozumu, kalinlik ve
    asimetri icin tek hattin (kalin, asimetrik / ince, simetrik) oraniyla olceklenir.
    b = h1 + t + h2. Doner: (Zdiff, Zeven)."""
    b = h1 + t + h2
    a, c = math.pi * w / (2.0 * b), math.pi * (w + s) / (2.0 * b)
    ke = math.tanh(a) * math.tanh(c)
    ko = math.tanh(a) / math.tanh(c)
    k1 = 1.0 / math.cosh(a)                     # tek hat, sifir kalinlik
    pre = ETA0 / (4.0 * math.sqrt(er))
    z_e0 = pre * ellipk(1.0 - ke * ke) / ellipk(ke * ke)
    z_o0 = pre * ellipk(1.0 - ko * ko) / ellipk(ko * ko)
    z_s0 = pre * ellipk(k1 * k1) / ellipk(1.0 - k1 * k1)
    scale = stripline(w, h1, h2, t, er)[0] / z_s0
    # Kalin izlerde iki iz kenari arasindaki ek kapasitans (tek mod, orta duzlem sanal
    # toprak): paralel plaka yaklasiminin yarisi; kalan kisim olcekte zaten var.
    # fd2d ile karsilastirmada %3 icinde (tests/test_solvers.py). Yine de tahmin.
    y_gap = 0.5 * math.sqrt(er) * 2.0 * t / (s * ETA0)
    z_o = 1.0 / (1.0 / (z_o0 * scale) + y_gap)
    return 2.0 * z_o, z_e0 * scale
