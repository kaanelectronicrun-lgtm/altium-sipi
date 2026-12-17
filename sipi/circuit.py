"""Devre analizi: goz diyagrami, TDR, crosstalk, PDN ve overshoot simulasyonu.

Hesaplama motoru secilebilir:
  ngspice  Devre ngspice ile zaman (tran) ve frekans (ac) domeninde cozulur; ayni devre numpy ile
           de cozulur ve iki sonucun farki raporlanir.
  numpy    Ayni devreler ABCD zinciri + FFT ile cozulur (harici arac gerekmez, daha hizli).
  auto     ngspice kuruluysa ngspice, degilse numpy.

ngspice istenip bulunamazsa numpy ile devam edilir ve sonucta bu not yazilir.

Kanal modeli: netin bolumleri kayipsiz hat (Z0, eps_eff, uzunluk) + netteki via'lar (analitik pi).
Overshoot: alici yuksek empedansli (CMOS giris, 10 kohm || 2 pF), surucu rules.driver_ohm (varsayilan 25 ohm).
"""
from __future__ import annotations

import math
import time
from pathlib import Path

import numpy as np

from .model import Board, Rules
from .solvers import extools
from .solvers import ngspice as ng

ENGINES = ("auto", "ngspice", "numpy")
R_RX, C_RX = 1e4, 2e-12


def resolve_engine(engine: str | None) -> tuple[str, str | None]:
    """(kullanilan motor, not). Not: ngspice istendi ama yoksa aciklama."""
    engine = (engine or "auto").lower()
    if engine not in ENGINES:
        raise ValueError(f"Bilinmeyen motor: {engine}. Secenekler: {', '.join(ENGINES)}")
    have = extools.find("ngspice") is not None
    if engine == "numpy":
        return "numpy", None
    if have:
        return "ngspice", None
    if engine == "ngspice":
        return "numpy", "ngspice bulunamadı, numpy ile devam edildi"
    return "numpy", "ngspice kurulu değil; numpy kullanıldı"


def ngspice_status() -> str | None:
    return extools.version("ngspice") if extools.find("ngspice") else None


# --------------------------------------------------------------------------- kanal
def channel_elems(net: dict, via_pi=None) -> list:
    segs = net.get("segments") or []
    els: list = [ng.Line.from_z0(s["z0"], s["eps_eff"], max(s["length_mm"], 1e-3) * 1e-3, name=s.get("layer", "line"))
                 for s in segs if s.get("z0") and s.get("eps_eff")]
    nv = int(net.get("vias") or 0)
    if els and nv and via_pi is not None:
        k = max(1, len(els) // 2)
        els = els[:k] + [via_pi] * nv + els[k:]
    return els


def _tdr_numpy(elems, z_term=50.0, rise=35e-12, z_src=50.0, dt=1e-12):
    td = sum(e.td for e in elems if isinstance(e, ng.Line))
    t_stop = max(4 * td + 10 * rise, 2e-9)
    t0 = 20e-12
    t, f = ng._grid(t_stop * 2, dt)
    T = ng.abcd(elems, f)
    zin = (T[:, 0, 0] * z_term + T[:, 0, 1]) / (T[:, 1, 0] * z_term + T[:, 1, 1])
    v = ng._freq_to_time(zin / (zin + z_src), ng._ramp(t, t0, rise), dt)
    v = np.clip(v, 1e-6, 1 - 1e-6)
    win = (t > t0 + rise) & (t < t_stop)
    return t[win], (z_src * v / (1 - v))[win]


def _step_numpy(elems, z_src, rise, t_stop, dt):
    t, f = ng._grid(t_stop * 2, dt)
    T = ng.abcd(elems, f)
    zl = 1.0 / (1.0 / R_RX + 2j * math.pi * f * C_RX)
    H = zl / (T[:, 0, 0] * zl + T[:, 0, 1] + z_src * (T[:, 1, 0] * zl + T[:, 1, 1]))
    v = ng._freq_to_time(H, ng._ramp(t, 20e-12, rise), dt)
    m = t < t_stop
    return t[m], v[m]


def _step_ngspice(elems, z_src, rise, t_stop, dt):
    lines, nout = ng._spice_elems(elems, "n0")
    deck = ["* overshoot", f"V1 src 0 PWL(0 0 20p 0 {20e-12 + rise:.4g} 1 1 1)", f"Rs src n0 {z_src}",
            *lines, f"Rrx {nout} 0 {R_RX}", f"Crx {nout} 0 {C_RX}"]
    r = ng.run_deck("\n".join(deck), [f"v({nout})"], f"tran {dt:.3g} {t_stop:.4g} 0 {dt:.3g}")
    return r["x"], r[f"v({nout})"]


def _overshoot(t, v):
    final = float(np.median(v[int(0.8 * len(v)):]))
    if final <= 0:
        return {"overshoot_pct": None, "undershoot_pct": None, "settle_ns": None}
    peak = float(v.max())
    i_pk = int(np.argmax(v))
    low_after = float(v[i_pk:].min())
    band = np.abs(v - final) > 0.05 * final
    settle = float(t[np.nonzero(band)[0][-1]]) if band.any() else 0.0
    return {"overshoot_pct": round(100 * (peak - final) / final, 1),
            "undershoot_pct": round(100 * max(final - low_after, 0) / final, 1),
            "settle_ns": round(settle * 1e9, 2)}


# --------------------------------------------------------------------------- ana akis
def run(board: Board, rules: Rules, results: dict, vias: list[dict], out_dir: Path | None = None,
        pdn_spec: dict | None = None, bitrate: float = 3.2e9, engine: str | None = "auto",
        max_nets: int = 6, log=print) -> dict:
    """results: controller.analyze sonucu (nets, crosstalk). vias: analyses.via_analytic ciktisi (_pi dahil).
    pdn_spec: analyses.pdn_spec ciktisi (spec, z_target) ya da None."""
    used, note = resolve_engine(engine)
    t0 = time.perf_counter()
    rise = (rules.rise_time_ps or 100) * 1e-12
    z_drv = float(getattr(rules, "driver_ohm", 25.0) or 25.0)
    pi_by_net = {}
    for v in vias:
        for n in v["nets"]:
            pi_by_net.setdefault(n, v["_pi"])
    out: dict = {"engine": used, "requested": engine or "auto", "note": note, "driver_ohm": z_drv,
                 "ngspice": ngspice_status(), "nets": [], "crosstalk": [], "pdn": None, "errors": []}

    def ng_try(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except Exception as e:                               # ngspice hatasi: numpy sonucu kalir
            out["errors"].append(f"{fn.__name__}: {type(e).__name__}: {str(e)[-200:]}")
            return None

    for net in (results.get("nets") or [])[:max_nets]:
        els = channel_elems(net, pi_by_net.get(net["net"]))
        if not els:
            continue
        td = sum(e.td for e in els if isinstance(e, ng.Line))
        row: dict = {"net": net["net"], "vias": int(net.get("vias") or 0), "delay_ps": round(td * 1e12, 1)}
        # TDR
        z0_ref = float(net.get("target_z0") or 50.0)
        tt, zz = _tdr_numpy(els, z_term=z0_ref)
        row["tdr"] = {"z_min": round(float(zz.min()), 1), "z_max": round(float(zz.max()), 1)}
        if used == "ngspice":
            r = ng_try(ng.tdr_compare, els, z_term=z0_ref)
            if r:
                row["tdr"] = {"z_min": round(r["z_min"][0], 1), "z_max": round(r["z_max"][0], 1),
                              "ng_vs_numpy_max_ohm": round(r["max_abs_diff_ohm"], 2)}
        # Overshoot (yuksek empedansli alici)
        t_stop = max(8 * td + 6 * rise, 3e-9)
        ts, vs = _step_numpy(els, z_drv, rise, t_stop, 2e-12)
        row["overshoot"] = _overshoot(ts, vs)
        if used == "ngspice":
            r = ng_try(_step_ngspice, els, z_drv, rise, t_stop, 2e-12)
            if r is not None:
                o_np = row["overshoot"]["overshoot_pct"]
                row["overshoot"] = _overshoot(*r)
                row["overshoot"]["numpy_overshoot_pct"] = o_np
        # Goz
        if used == "ngspice":
            r = ng_try(ng.eye_compare, els, bitrate)
            if r:
                row["eye"] = {"height_pct": round(100 * r["ngspice"]["eye_height"] / 0.5, 1),
                              "width_ui": round(r["ngspice"]["eye_width_ui"], 2),
                              "numpy_height_pct": round(100 * r["numpy"]["eye_height"] / 0.5, 1)}
        if "eye" not in row:
            from .analyses import eye_numpy
            m = eye_numpy(els, bitrate)
            row["eye"] = {"height_pct": round(100 * m["eye_height"] / m["eye_height_ideal"], 1),
                          "width_ui": round(m["eye_width_ui"], 2)}
        row["eye"]["bitrate_gbps"] = round(bitrate / 1e9, 3)
        out["nets"].append(row)

    # Crosstalk: kuplajli bolumler (fd2d L/C matrisleri, kayipsiz CPL)
    try:
        from .emcheck import _fd2d_mats, collect_sections
        secs = [s for s in collect_sections(board, rules) if s["s"] is not None][:6]
    except Exception as e:                                   # pragma: no cover
        secs = []
        out["errors"].append(f"crosstalk bolumleri: {e}")
    for sec in secs:
        m, _ = _fd2d_mats(board, sec["layer"], sec["w"], sec["s"])
        L, C = np.asarray(m.l), np.asarray(m.c)
        length = sec["length"] * 1e-3
        item = {"nets": sec["nets"], "layer": sec["layer"], "length_mm": round(sec["length"], 1),
                "kind": sec.get("pair", "")}
        r = ng_try(ng.crosstalk_compare, L, C, length, rise=rise) if used == "ngspice" else None
        if r:
            item.update(next_mv=round(1e3 * r["next_ngspice"], 1), fext_mv=round(1e3 * r["fext_ngspice"], 1),
                        numpy_next_mv=round(1e3 * r["next_numpy"], 1), numpy_fext_mv=round(1e3 * r["fext_numpy"], 1))
        else:
            z0 = math.sqrt(L[0, 0] / C[0, 0])
            tdx = length * math.sqrt(L[0, 0] * C[0, 0])
            t, (_va, vn, vf) = ng._cpl_s_time(L, C, length, z0, rise, 3 * tdx + 4 * rise + 0.5e-9, 1e-12)
            item.update(next_mv=round(1e3 * float(vn[np.argmax(np.abs(vn))]), 1),
                        fext_mv=round(1e3 * float(vf[np.argmax(np.abs(vf))]), 1))
        item["v_incident_mv"] = 500.0
        out["crosstalk"].append(item)

    # PDN
    if pdn_spec:
        spec, z_t = pdn_spec["spec"], pdn_spec["z_target"]
        r = ng_try(ng.pdn_compare, spec, z_t) if used == "ngspice" else None
        if r:
            out["pdn"] = {"rail": pdn_spec.get("rail"), "z_max_mohm": round(r["z_max"] * 1e3, 1),
                          "f_at_z_max_mhz": round(r["f_at_z_max"] / 1e6, 2), "z_target_mohm": round(z_t * 1e3, 1),
                          "passes": r["passes"], "ng_vs_numpy_max_rel": float(f"{r['max_rel_diff']:.2e}")}
        else:
            f = np.logspace(math.log10(spec.f_start), math.log10(spec.f_stop), 241)
            z = np.abs(ng.pdn_numpy(spec, f))
            out["pdn"] = {"rail": pdn_spec.get("rail"), "z_max_mohm": round(float(z.max()) * 1e3, 1),
                          "f_at_z_max_mhz": round(float(f[np.argmax(z)]) / 1e6, 2),
                          "z_target_mohm": round(z_t * 1e3, 1), "passes": bool((z <= z_t).all())}
    out["seconds"] = round(time.perf_counter() - t0, 2)
    return out


def html(c: dict) -> str:
    eng = "ngspice" if c["engine"] == "ngspice" else "numpy"
    L = [f"<b>Devre analizi</b> ({eng}, {c.get('seconds', 0):g} s; kayıpsız hat + via, "
         f"overshoot: sürücü {c.get('driver_ohm', 25):g} Ω, alıcı 10 kΩ || 2 pF)"]
    if c.get("note"):
        L.append(f'&nbsp;&nbsp;<span style="color:#fcd34d">{c["note"]}</span>')
    for r in c.get("nets", []):
        o = r["overshoot"]
        ov = o["overshoot_pct"]
        ovs = f'<span style="color:#fcd34d">%{ov}</span>' if ov is not None and ov > 15 else f"%{ov}"
        L.append(f"&nbsp;&nbsp;{r['net']}: TDR {r['tdr']['z_min']:g}-{r['tdr']['z_max']:g} Ω, "
                 f"overshoot {ovs}, göz %{r['eye']['height_pct']:g} / {r['eye']['width_ui']:g} UI")
    for x in c.get("crosstalk", []):
        L.append(f"&nbsp;&nbsp;{' / '.join(x['nets'])}: NEXT {x['next_mv']:g} mV, FEXT {x['fext_mv']:g} mV "
                 f"(500 mV gelen dalga, {x['length_mm']:g} mm)")
    p = c.get("pdn")
    if p:
        L.append(f"&nbsp;&nbsp;PDN {p['rail']}: en yüksek {p['z_max_mohm']:g} mΩ @ {p['f_at_z_max_mhz']:g} MHz, "
                 f"hedef {p['z_target_mohm']:g} mΩ, {'geçiyor' if p['passes'] else 'aşıyor'}")
    for e in c.get("errors", [])[:3]:
        L.append(f'&nbsp;&nbsp;<span style="color:#fca5a5">{e}</span>')
    return "<br>".join(L)
