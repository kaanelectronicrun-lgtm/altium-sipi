"""ngspice adaptoru: TDR, kuplajli hat crosstalk'u, PRBS goz diyagrami ve PDN empedansi.

ngspice-42'de HSPICE'in W-elemani yoktur. Esdegerleri kullanilir:
  T    kayipsiz hat (Z0, TD)                  -> tek hat, kayipsiz
  TXL  RLGC'li tek hat (sabit R, G)            -> tek hat, kayipli
  CPL  RLGC matrisli kuplajli hat (R L G C)   -> crosstalk
Frekansa bagli kayip (skin effect, tan d) icin skrf tarafindaki Touchstone kullanilir.

Her fonksiyon ayni kanali numpy/scikit-rf ile de cozer; ikisinin farki raporlanir.
Tum uzunluklar metre, zaman saniye.
"""
from __future__ import annotations

import math
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from . import extools

C0 = 299792458.0


# --------------------------------------------------------------------------- calistirma
def run_deck(deck: str, vectors: list[str], analysis_cmd: str, timeout: float = 300.0) -> dict[str, np.ndarray]:
    """deck: devre (son '.end' olmadan); analysis_cmd: 'tran ...' veya 'ac ...'.
    Doner: {'x': zaman/frekans, vektor: deger (ac'de kompleks)}."""
    exe = extools.require("ngspice")
    with tempfile.TemporaryDirectory(prefix="sipi_ng_") as d:
        out = Path(d) / "out.txt"
        is_ac = analysis_cmd.strip().lower().startswith("ac")
        cols = []
        for v in vectors:
            cols += [f"real({v})", f"imag({v})"] if is_ac else [v]
        ctl = [".control", "set wr_singlescale", "set wr_vecnames", "set filetype=ascii",
               analysis_cmd, f"wrdata {out.name} " + " ".join(cols), "quit", ".endc", ".end"]
        (Path(d) / "deck.cir").write_text(deck.rstrip() + "\n" + "\n".join(ctl) + "\n")
        r = extools.run([exe, "-b", "deck.cir"], cwd=d, timeout=timeout)
        if not out.exists():
            raise RuntimeError("ngspice cikti yazmadi:\n" + (r.stdout + r.stderr)[-3000:])
        data = np.loadtxt(out, skiprows=1)
    res = {"x": data[:, 0]}
    if is_ac:
        for i, v in enumerate(vectors):
            res[v] = data[:, 1 + 2 * i] + 1j * data[:, 2 + 2 * i]
    else:
        for i, v in enumerate(vectors):
            res[v] = data[:, 1 + i]
    return res


# --------------------------------------------------------------------------- kanal elemanlari
@dataclass
class Line:
    """Tek iletim hatti. RLGC birim uzunluk (ohm/m, H/m, S/m, F/m)."""
    l: float
    c: float
    length: float
    r: float = 0.0
    g: float = 0.0
    name: str = "line"

    @property
    def z0(self) -> float:
        return math.sqrt(self.l / self.c)

    @property
    def td(self) -> float:
        return self.length * math.sqrt(self.l * self.c)

    @classmethod
    def from_z0(cls, z0: float, eps_eff: float, length: float, **kw) -> "Line":
        v = C0 / math.sqrt(eps_eff)
        return cls(l=z0 / v, c=1.0 / (z0 * v), length=length, **kw)


@dataclass
class ViaPi:
    """Via esdeger devresi: C1 - (L, R) - C2 (pi). Birimler H, F, ohm."""
    l: float
    c1: float
    c2: float
    r: float = 0.0
    name: str = "via"


def _spice_elems(elems, n_in: str, tag: str = "") -> tuple[list[str], str]:
    lines, node = [], n_in
    for k, e in enumerate(elems):
        nxt = f"n{tag}{k + 1}"
        if isinstance(e, Line):
            if e.r == 0 and e.g == 0:
                lines.append(f"T{tag}{k} {node} 0 {nxt} 0 Z0={e.z0:.6g} TD={e.td:.6g}")
            else:
                lines.append(f"Y{tag}{k} {node} 0 {nxt} 0 txm{tag}{k}")
                lines.append(f".model txm{tag}{k} txl R={max(e.r, 1e-6):.6g} L={e.l:.6g} G={e.g:.6g} "
                             f"C={e.c:.6g} length={e.length:.6g}")
        elif isinstance(e, ViaPi):
            mid = f"m{tag}{k}"
            lines += [f"Cv{tag}{k}a {node} 0 {e.c1:.6g}",
                      f"Lv{tag}{k} {node} {mid} {e.l:.6g}",
                      f"Rv{tag}{k} {mid} {nxt} {max(e.r, 1e-9):.6g}",
                      f"Cv{tag}{k}b {nxt} 0 {e.c2:.6g}"]
        else:
            raise TypeError(e)
        node = nxt
    return lines, node


# --------------------------------------------------------------------------- frekans tarafi (numpy / skrf)
def abcd(elems, f: np.ndarray) -> np.ndarray:
    w = 2 * math.pi * f
    T = np.tile(np.eye(2, dtype=complex), (len(f), 1, 1))
    for e in elems:
        if isinstance(e, Line):
            Z = e.r + 1j * w * e.l
            Y = e.g + 1j * w * e.c
            gam = np.sqrt(Z * Y)
            zc = np.sqrt(Z / Y)
            gl = gam * e.length
            M = np.empty_like(T)
            M[:, 0, 0] = np.cosh(gl); M[:, 0, 1] = zc * np.sinh(gl)
            M[:, 1, 0] = np.sinh(gl) / zc; M[:, 1, 1] = np.cosh(gl)
        else:
            def shunt(c):
                m = np.tile(np.eye(2, dtype=complex), (len(f), 1, 1)); m[:, 1, 0] = 1j * w * c; return m
            ser = np.tile(np.eye(2, dtype=complex), (len(f), 1, 1)); ser[:, 0, 1] = e.r + 1j * w * e.l
            M = shunt(e.c1) @ ser @ shunt(e.c2)
        T = T @ M
    return T


def s_params(elems, f: np.ndarray, z_ref: float = 50.0) -> np.ndarray:
    T = abcd(elems, f)
    A, B, C, D = T[:, 0, 0], T[:, 0, 1], T[:, 1, 0], T[:, 1, 1]
    den = A + B / z_ref + C * z_ref + D
    S = np.empty((len(f), 2, 2), dtype=complex)
    S[:, 0, 0] = (A + B / z_ref - C * z_ref - D) / den
    S[:, 0, 1] = 2 * (A * D - B * C) / den
    S[:, 1, 0] = 2 / den
    S[:, 1, 1] = (-A + B / z_ref - C * z_ref + D) / den
    return S


def to_network(elems, f: np.ndarray, name: str, z_ref: float = 50.0):
    import skrf as rf
    return rf.Network(frequency=rf.Frequency.from_f(f, unit="Hz"), s=s_params(elems, f, z_ref), z0=z_ref, name=name)


def _ramp(t, t0, tr):
    return np.clip((t - t0) / tr, 0.0, 1.0)


def _freq_to_time(H: np.ndarray, x: np.ndarray, dt: float) -> np.ndarray:
    """Dogrusal sistem cevabi: H(f) (rfft ekseninde), giris x(t).
    Basamak gibi sifira donmeyen girislerde dairesel konvolusyon sicramasini onlemek icin
    turev uzerinden cozulur: y = x0 H(0) + kumulatif toplam(h * dx)."""
    n = len(x)
    dx = np.diff(x, prepend=x[0])
    return x[0] * np.real(H[0]) + np.cumsum(np.fft.irfft(np.fft.rfft(dx) * H, n))


def _grid(t_stop: float, dt: float):
    n = int(2 ** math.ceil(math.log2(t_stop / dt)))
    t = np.arange(n) * dt
    f = np.fft.rfftfreq(n, dt)
    f[0] = 1e3                                     # DC: modelin 1 kHz degeri
    return t, f


# --------------------------------------------------------------------------- TDR
def tdr_compare(elems, z_term: float = 50.0, rise: float = 35e-12, z_src: float = 50.0,
                t_stop: float | None = None, dt: float = 1e-12) -> dict:
    td = sum(e.td for e in elems if isinstance(e, Line))
    t_stop = t_stop or max(4 * td + 10 * rise, 2e-9)
    t0 = 20e-12
    lines, nout = _spice_elems(elems, "n0")
    deck = ["* TDR", f"V1 src 0 PWL(0 0 {t0:.4g} 0 {t0 + rise:.4g} 1 1 1)", f"Rs src n0 {z_src}",
            *lines, f"Rt {nout} 0 {z_term}"]
    ng = run_deck("\n".join(deck), ["v(n0)"], f"tran {dt:.3g} {t_stop:.4g} 0 {dt:.3g}")
    t_ng, v_ng = ng["x"], ng["v(n0)"]

    t, f = _grid(t_stop * 2, dt)
    T = abcd(elems, f)
    zin = (T[:, 0, 0] * z_term + T[:, 0, 1]) / (T[:, 1, 0] * z_term + T[:, 1, 1])
    H = zin / (zin + z_src)
    v_np = _freq_to_time(H, _ramp(t, t0, rise), dt)

    def z_of(v):
        v = np.clip(v, 1e-6, 1 - 1e-6)
        return z_src * v / (1 - v)
    z_ng = z_of(np.interp(t, t_ng, v_ng))
    z_np = z_of(v_np)
    win = (t > t0 + rise) & (t < t_stop)
    diff = np.abs(z_ng - z_np)[win]
    return {"t": t[win], "z_ngspice": z_ng[win], "z_numpy": z_np[win],
            "max_abs_diff_ohm": float(diff.max()), "rms_diff_ohm": float(np.sqrt(np.mean(diff ** 2))),
            "z_min": (float(z_ng[win].min()), float(z_np[win].min())),
            "z_max": (float(z_ng[win].max()), float(z_np[win].max()))}


# --------------------------------------------------------------------------- kuplajli hat crosstalk
def _cpl_s_time(Lm, Cm, length, r_term, rise, t_stop, dt, t0=20e-12):
    """Iki iletkenli kayipsiz kuplajli hat, tum uclar r_term ile sonlu, saldirgan yakin uctan
    rampali kaynak. Zincir matrisi expm ile; doner (t, v_aggr_near, v_vict_near, v_vict_far)."""
    from scipy.linalg import expm
    t, f = _grid(t_stop * 2, dt)
    w = 2 * math.pi * f
    N = 2
    out = np.zeros((len(f), 3), dtype=complex)
    Rt = np.eye(N) * r_term
    for i, wi in enumerate(w):
        A = np.zeros((2 * N, 2 * N), dtype=complex)
        A[:N, N:] = -1j * wi * Lm
        A[N:, :N] = -1j * wi * Cm
        P = expm(A * length)            # [V(l); I(l)] = P [V(0); I(0)]
        P11, P12, P21, P22 = P[:N, :N], P[:N, N:], P[N:, :N], P[N:, N:]
        # uzak uc: V(l) = Rt I(l)  ->  (P11 - Rt P21) V0 + (P12 - Rt P22) I0 = 0
        # yakin uc: Vs e1 = V0 + Rt I0
        M = np.zeros((2 * N, 2 * N), dtype=complex)
        M[:N, :N] = P11 - Rt @ P21
        M[:N, N:] = P12 - Rt @ P22
        M[N:, :N] = np.eye(N)
        M[N:, N:] = Rt
        b = np.zeros(2 * N, dtype=complex); b[N] = 1.0
        x = np.linalg.solve(M, b)
        V0, I0 = x[:N], x[N:]
        Vl = P11 @ V0 + P12 @ I0
        out[i] = [V0[0], V0[1], Vl[1]]
    src = _ramp(t, t0, rise)
    return t, [_freq_to_time(out[:, k], src, dt) for k in range(3)]


def crosstalk_compare(l_mat: np.ndarray, c_mat: np.ndarray, length: float, rise: float = 100e-12,
                      r_term: float | None = None, dt: float = 1e-12) -> dict:
    """l_mat, c_mat: 2x2 (H/m, F/m; C Maxwell bicimi, kosegen disi negatif)."""
    l_mat, c_mat = np.asarray(l_mat), np.asarray(c_mat)
    z0 = math.sqrt(l_mat[0, 0] / c_mat[0, 0])
    r_term = r_term or z0
    td = length * math.sqrt(l_mat[0, 0] * c_mat[0, 0])
    t_stop = 3 * td + 4 * rise + 0.5e-9
    t0 = 20e-12
    deck = ["* CPL crosstalk", f"V1 src 0 PWL(0 0 {t0:.4g} 0 {t0 + rise:.4g} 1 1 1)",
            f"Rs1 src a0 {r_term}", f"Rs2 v0 0 {r_term}",
            "P1 a0 v0 0 a1 v1 0 cplm",
            f".model cplm cpl R=1e-3 0 1e-3 L={l_mat[0, 0]:.6g} {l_mat[0, 1]:.6g} {l_mat[1, 1]:.6g} "
            f"G=0 0 0 C={c_mat[0, 0]:.6g} {c_mat[0, 1]:.6g} {c_mat[1, 1]:.6g} length={length:.6g}",
            f"Rl1 a1 0 {r_term}", f"Rl2 v1 0 {r_term}"]
    ng = run_deck("\n".join(deck), ["v(a0)", "v(v0)", "v(v1)"], f"tran {dt:.3g} {t_stop:.4g} 0 {dt:.3g}")
    t, (va, vn, vf) = _cpl_s_time(l_mat, c_mat, length, r_term, rise, t_stop, dt, t0)
    win = t < t_stop
    vn_ng = np.interp(t, ng["x"], ng["v(v0)"]); vf_ng = np.interp(t, ng["x"], ng["v(v1)"])
    v_inc = 0.5
    kb = 0.25 * (l_mat[0, 1] / l_mat[0, 0] + (-c_mat[0, 1]) / c_mat[0, 0])
    kf = 0.5 * ((-c_mat[0, 1]) / c_mat[0, 0] - l_mat[0, 1] / l_mat[0, 0])
    next_formula = kb * v_inc * min(1.0, 2 * td / rise)
    fext_formula = kf * td / rise * v_inc            # rampa suresi boyunca sabit FEXT darbesi
    pk = lambda v: float(v[np.argmax(np.abs(v[win]))])
    return {"next_ngspice": pk(vn_ng), "next_numpy": pk(vn), "next_formula": next_formula,
            "fext_ngspice": pk(vf_ng), "fext_numpy": pk(vf), "fext_formula": fext_formula,
            "v_incident": v_inc, "td_s": td, "t": t[win], "v_next_ng": vn_ng[win], "v_fext_ng": vf_ng[win]}


# --------------------------------------------------------------------------- PRBS goz
def prbs7(n_bits: int, seed: int = 0x7F) -> np.ndarray:
    s, out = seed, []
    for _ in range(n_bits):
        b = ((s >> 6) ^ (s >> 5)) & 1
        s = ((s << 1) | b) & 0x7F
        out.append(b)
    return np.array(out)


def _pwl_bits(bits, ui, rise, v_hi=1.0, t0=0.0):
    pts = [(0.0, v_hi * bits[0])]
    for k in range(1, len(bits)):
        if bits[k] != bits[k - 1]:
            ts = t0 + k * ui - rise / 2
            pts += [(ts, v_hi * bits[k - 1]), (ts + rise, v_hi * bits[k])]
    return pts


def eye_metrics(t, v, ui, bits, skip_ui=10, n_phase=64):
    """Goz yuksekligi ve genisligi. Her ornek, gonderilen bit ile etiketlenir (gecikme
    capraz korelasyonla bulunur); fazdaki aciklik = min(v | bit=1) - max(v | bit=0).
    Yukseklik: en iyi fazdaki aciklik. Genislik: acikligin pozitif oldugu faz orani (UI)."""
    dt = t[1] - t[0]
    tu = np.arange(t[0], t[-1], ui / 16)
    vu = np.interp(tu, t, v)
    ref = bits[np.minimum((tu / ui).astype(int), len(bits) - 1)].astype(float)
    lag = np.argmax(np.correlate(vu - vu.mean(), ref - ref.mean(), "full")) - (len(ref) - 1)
    delay = max(lag, 0) * ui / 16
    m = t >= skip_ui * ui + delay
    tt, vv = t[m], v[m]
    k = ((tt - delay) / ui).astype(int)
    ok = k < len(bits)
    tt, vv, k = tt[ok], vv[ok], k[ok]
    lab = bits[k]
    ph = ((tt - delay) % ui) / ui
    op = np.full(n_phase, -np.inf)
    for i in range(n_phase):
        sel = (ph >= i / n_phase) & (ph < (i + 1) / n_phase)
        hi, lo = vv[sel & (lab == 1)], vv[sel & (lab == 0)]
        if len(hi) and len(lo):
            op[i] = hi.min() - lo.max()
    return {"eye_height": float(op.max()), "eye_width_ui": float((op > 0).mean()),
            "best_phase_ui": float(np.argmax(op) / n_phase), "delay_s": float(delay)}


def eye_compare(elems, bitrate: float, n_bits: int = 254, rise: float | None = None,
                z_src: float = 50.0, z_term: float = 50.0, dt: float = 2e-12, png: str | None = None) -> dict:
    ui = 1.0 / bitrate
    rise = rise or 0.3 * ui
    bits = prbs7(n_bits)
    pts = _pwl_bits(bits, ui, rise)
    t_stop = n_bits * ui
    pwl = " ".join(f"{a:.5g} {b:g}" for a, b in pts)
    lines, nout = _spice_elems(elems, "n0")
    deck = ["* PRBS7 goz", f"V1 src 0 PWL({pwl})", f"Rs src n0 {z_src}", *lines, f"Rt {nout} 0 {z_term}"]
    ng = run_deck("\n".join(deck), [f"v({nout})"], f"tran {dt:.3g} {t_stop:.4g} 0 {dt:.3g}")
    t_ng, v_ng = ng["x"], ng[f"v({nout})"]

    t, f = _grid(t_stop, dt)
    T = abcd(elems, f)
    H = z_term / (T[:, 0, 0] * z_term + T[:, 0, 1] + z_src * (T[:, 1, 0] * z_term + T[:, 1, 1]))
    x = np.interp(t, [p[0] for p in pts] + [t[-1] + 1], [p[1] for p in pts] + [pts[-1][1]])
    # periyodik uzanti ile dairesel konvolusyon hatasini azalt: diziyi tekrar et
    v_np = _freq_to_time(H, x, dt)
    m_ng = eye_metrics(t_ng, v_ng, ui, bits)
    m_np = eye_metrics(t, v_np, ui, bits)
    if png:
        _eye_png(png, [(t_ng, v_ng, "ngspice"), (t, v_np, "numpy/skrf")], ui)
    return {"ngspice": m_ng, "numpy": m_np, "ui_s": ui, "bitrate": bitrate}


def _eye_png(path, traces, ui, skip_ui=10):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, len(traces), figsize=(5 * len(traces), 3.5), sharey=True)
    for ax, (t, v, lbl) in zip(np.atleast_1d(axes), traces):
        k0 = int(skip_ui)
        nui = int(t[-1] / ui)
        for k in range(k0, nui - 2):
            m = (t >= (k - 0.5) * ui) & (t <= (k + 1.5) * ui)
            ax.plot((t[m] - k * ui) / ui, v[m], color="C0", alpha=0.15, lw=0.8)
        ax.set_title(lbl); ax.set_xlabel("UI"); ax.grid(alpha=0.3)
    np.atleast_1d(axes)[0].set_ylabel("V")
    fig.tight_layout(); fig.savefig(path, dpi=110); plt.close(fig)


# --------------------------------------------------------------------------- PDN
@dataclass
class Cap:
    c: float
    esr: float
    esl: float
    n: int = 1
    mount_l: float = 0.0      # FastHenry'den: montaj + duzlem yayilma enduktansi
    name: str = "C"


@dataclass
class PdnSpec:
    vrm_r: float = 2e-3
    vrm_l: float = 20e-9
    plane_c: float = 0.0       # duzlem cifti kapasitansi
    caps: list[Cap] = field(default_factory=list)
    f_start: float = 1e3
    f_stop: float = 1e9
    points_per_dec: int = 40


def pdn_deck(spec: PdnSpec) -> str:
    L = ["* PDN empedansi", "I1 0 ic AC 1", f"Rvrm ic vr {spec.vrm_r:.6g}", f"Lvrm vr 0 {spec.vrm_l:.6g}"]
    if spec.plane_c > 0:
        L.append(f"Cpl ic 0 {spec.plane_c:.6g}")
    for k, c in enumerate(spec.caps):
        n = max(c.n, 1)
        L += [f"Cc{k} ic x{k} {c.c * n:.6g}", f"Rc{k} x{k} y{k} {c.esr / n:.6g}",
              f"Lc{k} y{k} 0 {(c.esl + c.mount_l) / n:.6g}"]
    return "\n".join(L)


def pdn_numpy(spec: PdnSpec, f: np.ndarray) -> np.ndarray:
    w = 2 * math.pi * f
    Y = 1.0 / (spec.vrm_r + 1j * w * spec.vrm_l) + 1j * w * spec.plane_c
    for c in spec.caps:
        n = max(c.n, 1)
        Y = Y + 1.0 / (c.esr / n + 1j * w * (c.esl + c.mount_l) / n + 1.0 / (1j * w * c.c * n))
    return 1.0 / Y


def pdn_compare(spec: PdnSpec, z_target: float | None = None, png: str | None = None) -> dict:
    ng = run_deck(pdn_deck(spec), ["v(ic)"],
                  f"ac dec {spec.points_per_dec} {spec.f_start:g} {spec.f_stop:g}")
    f = ng["x"]
    z_ng = np.abs(ng["v(ic)"])
    z_np = np.abs(pdn_numpy(spec, f))
    rel = np.abs(z_ng - z_np) / z_np
    res = {"f": f, "z_ngspice": z_ng, "z_numpy": z_np, "max_rel_diff": float(rel.max()),
           "z_max": float(z_ng.max()), "f_at_z_max": float(f[np.argmax(z_ng)])}
    if z_target:
        bad = f[z_ng > z_target]
        res.update({"z_target": z_target, "passes": bool(len(bad) == 0),
                    "violation_band_hz": (float(bad.min()), float(bad.max())) if len(bad) else None})
    if png:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(6.5, 3.8))
        ax.loglog(f, z_ng, label="ngspice")
        ax.loglog(f, z_np, "--", label="numpy")
        if z_target:
            ax.axhline(z_target, color="r", lw=1, label="hedef")
        ax.set_xlabel("Hz"); ax.set_ylabel("|Z| ohm"); ax.grid(which="both", alpha=0.3); ax.legend()
        fig.tight_layout(); fig.savefig(png, dpi=110); plt.close(fig)
    return res
