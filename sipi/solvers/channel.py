"""scikit-rf ile kanal modeli: kayipli iletim hatti, kaskad, Touchstone, TDR.

Kayip modeli (ilk surum, yaklasik):
  - Dielektrik: alpha_d = (pi f / c) * er (eeff-1) tan_d / (sqrt(eeff) (er-1))
  - Iletken:    alpha_c = Rs / (Z0 * w), Rs = sqrt(pi f mu0 / sigma)
    (referans duzlemi akimi ve yuzey puruzlulugu ihmal; gercek kayip biraz daha yuksek)
Dispersiyon (Djordjevic-Sarkar) ve puruzluluk (Huray) sonraki surumde.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import skrf as rf
from skrf.media import DefinedGammaZ0

C0 = 299792458.0
MU0 = 1.25663706212e-6


@dataclass
class LineSegment:
    z0: float            # ohm
    eps_eff: float
    er: float            # dolgu malzemesi er (dielektrik kaybinin dolum faktoru icin)
    tan_d: float
    width_mm: float
    length_mm: float
    sigma: float = 5.8e7


def frequency(f_max_ghz: float, points: int) -> rf.Frequency:
    # TDR icin esit aralikli ve DC'ye yakin baslayan bir eksen gerekir
    step = f_max_ghz / points
    return rf.Frequency(step, f_max_ghz, points, unit="GHz")


def alpha_np_per_m(seg: LineSegment, f: np.ndarray) -> np.ndarray:
    if seg.er > 1.0 + 1e-9:
        fill = seg.er * (seg.eps_eff - 1.0) / (math.sqrt(seg.eps_eff) * (seg.er - 1.0))
    else:
        fill = 0.0
    alpha_d = math.pi * f / C0 * fill * seg.tan_d
    rs = np.sqrt(math.pi * f * MU0 / seg.sigma)
    alpha_c = rs / (seg.z0 * seg.width_mm * 1e-3)
    return alpha_d + alpha_c


def line_network(seg: LineSegment, freq: rf.Frequency, z_port: float = 50.0,
                 name: str = "line") -> rf.Network:
    f = freq.f
    beta = 2.0 * math.pi * f * math.sqrt(seg.eps_eff) / C0
    gamma = alpha_np_per_m(seg, f) + 1j * beta
    media = DefinedGammaZ0(frequency=freq, z0_port=z_port, z0=seg.z0, gamma=gamma)
    ntw = media.line(seg.length_mm * 1e-3, unit="m", name=name)
    return ntw


def cascade(segments: list[LineSegment], freq: rf.Frequency, name: str) -> rf.Network:
    ntw = None
    for i, s in enumerate(segments):
        n = line_network(s, freq, name=f"{name}_{i}")
        ntw = n if ntw is None else ntw ** n
    ntw.name = name
    return ntw


def tdr_impedance(ntw: rf.Network, z_ref: float = 50.0) -> tuple[np.ndarray, np.ndarray]:
    """Port 1'den bakan basamak TDR empedans profili. Doner: (t [ns], Z [ohm])."""
    s11 = ntw.s11.extrapolate_to_dc(kind="linear")
    t, rho = s11.step_response(window="hamming", pad=2000)
    rho = np.clip(np.real(rho), -0.99, 0.99)
    z = z_ref * (1.0 + rho) / (1.0 - rho)
    keep = t >= 0
    return t[keep] * 1e9, z[keep]


def insertion_loss_db(ntw: rf.Network, f_ghz: float) -> float:
    idx = int(np.argmin(np.abs(ntw.frequency.f - f_ghz * 1e9)))
    return float(ntw.s_db[idx, 1, 0])
