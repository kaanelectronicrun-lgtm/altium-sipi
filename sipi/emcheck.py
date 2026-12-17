"""Harici EM araclariyla capraz kontrol: fd2d / analitik / FasterCap / FastHenry / ngspice /
scikit-rf / openEMS sonuclarini ayni kart uzerinde yan yana koyar ve % farklari yazar.

  sipi emcheck Kart.sipi.json --rules rules.json [--pdn pdn.json] --out sonuc_em/

Cikti: emcheck.json, EMCHECK.md (tablolar), via Touchstone dosyalari (*.s2p), PNG'ler.
Bir arac kurulu degilse o sutun "yok" yazilir, digerleri calismaya devam eder.
"""
from __future__ import annotations

import json
import math
import os
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from . import geometry
from .controller import _diff_pairs, run_xs, xs_job
from .model import Board, Rules
from .solvers import extools, fastercap, fasthenry, fastercap3d, fd2d, ngspice as ng

C0 = 299792458.0
MU0 = 4e-7 * math.pi
EPS0 = 8.8541878128e-12


def pct(a, b):
    """a'nin b'ye gore yuzde farki."""
    if a is None or b is None or b == 0:
        return None
    return 100.0 * (a - b) / abs(b)


# --------------------------------------------------------------------------- kesitler
def collect_sections(board: Board, rules: Rules) -> list[dict]:
    planes = {c.id for c in board.stackup.copper if c.kind == "plane"}
    seen, out = set(), []
    for net in board.net_names():
        for g in geometry.group_segments(board, net):
            if g.layer in planes:
                continue
            key = (g.layer, round(g.width, 4), None)
            if key not in seen:
                seen.add(key); out.append({"layer": g.layer, "w": g.width, "s": None, "nets": [net], "length": g.length})
            else:
                next(o for o in out if (o["layer"], round(o["w"], 4), o["s"]) == key)["nets"].append(net)
    for p, n, _rule in _diff_pairs(board, rules):
        dom = geometry.dominant_run(geometry.parallel_runs(board.tracks_of(p), board.tracks_of(n), max_spacing=2.0))
        if dom:
            out.append({"layer": dom.layer, "w": dom.width, "s": dom.spacing, "nets": [p, n], "length": dom.length,
                        "pair": "diff"})
    names = board.net_names()
    for rule in rules.crosstalk:
        import fnmatch
        cand = [n for n in names if any(fnmatch.fnmatchcase(n, pt) for pt in rule.net_patterns)]
        dp = {frozenset((p, n)) for p, n, _ in _diff_pairs(board, rules)}
        for i, a in enumerate(cand):
            for b in cand[i + 1:]:
                if frozenset((a, b)) in dp:
                    continue
                worst = geometry.worst_coupling_run(geometry.parallel_runs(
                    board.tracks_of(a), board.tracks_of(b), max_spacing=rule.max_check_spacing_mm))
                if worst and worst.length >= rule.min_parallel_mm:
                    out.append({"layer": worst.layer, "w": worst.width, "s": worst.spacing, "nets": [a, b],
                                "length": worst.length, "pair": "xtalk"})
    return out


def section_table(board: Board, sections: list[dict], fc_budget_s: float = 120.0) -> list[dict]:
    have_fc = extools.available().get("fastercap", False)
    rows = []
    for sec in sections:
        job = xs_job(board, sec["layer"], sec["w"], sec["s"], "fd2d")
        # FasterCap ve analitik modelde lehim maskesi yok: karsilastirma maskesiz fd2d ile yapilir,
        # analizde kullanilan (maskeli) deger ayrica yazilir
        masked = job.get("sm_t", 0.0) > 0
        r_fd_mask = run_xs(job) if masked else None
        job = dict(job, sm_t=0.0) if masked else job
        r_fd = run_xs(job)
        r_an = run_xs(dict(job, solver="analytic"))
        r_fc = None
        if have_fc:
            try:
                r_fc = fastercap.solve_job(job, budget_s=fc_budget_s)
            except Exception as e:                         # pragma: no cover - arac hatasi raporlanir
                r_fc = {"error": str(e)[:300]}
        row = {"layer": sec["layer"], "kind": job["kind"], "w": sec["w"], "s": sec["s"], "nets": sec["nets"],
               "length_mm": round(sec["length"], 3), "fd2d": r_fd, "fd2d_with_mask": r_fd_mask, "analytic": r_an, "fastercap": r_fc}
        for q in ("z0", "eps_eff", "z_diff", "next_coeff", "fext_factor"):
            ref = r_fd.get(q)
            row[f"d_{q}_analytic_pct"] = pct(r_an.get(q), ref)
            row[f"d_{q}_fastercap_pct"] = pct((r_fc or {}).get(q), ref) if r_fc and "error" not in r_fc else None
        rows.append(row)
    return rows


def _fd2d_mats(board: Board, layer: str, w: float, s: float | None):
    ctx = board.stackup.cross_section(layer)
    if ctx.kind == "microstrip":
        xs = fd2d.microstrip_section(w, ctx.h1, ctx.t, ctx.er1, s=s)
    else:
        xs = fd2d.stripline_section(w, ctx.h1, ctx.h2, ctx.t, ctx.er1, ctx.er2, s=s)
    from . import controller
    return fd2d.solve(xs, refine=getattr(controller, "FD2D_REFINE", 1.0)), ctx


def _line(board: Board, layer: str, w: float, length_mm: float, f_ref: float) -> ng.Line:
    """Sabit RLGC'li hat: R ve G, f_ref'teki (yari bit hizi) iletken ve dielektrik kaybindan."""
    r, ctx = _fd2d_mats(board, layer, w, None)
    l = float(np.atleast_2d(r.l)[0, 0]); c = float(np.atleast_2d(r.c)[0, 0])
    z0 = math.sqrt(l / c)
    rs = math.sqrt(math.pi * f_ref * MU0 / 5.8e7)
    R = rs / (w * 1e-3) * 1.6                         # ~1.6: donus duzlemi akimi icin kaba katsayi
    G = 2 * math.pi * f_ref * c * (ctx.tan_d or 0.0)   # G = w C tan_d (microstrip'te biraz fazla)
    return ng.Line(l=l, c=c, length=length_mm * 1e-3, r=R, g=G, name=layer)


# --------------------------------------------------------------------------- via
def _z_levels(board: Board) -> list[dict]:
    """Ust yuzey z=0, asagi negatif. Her bakir icin ust, alt ve orta z."""
    z = 0.0
    out = []
    st = board.stackup
    for i, c in enumerate(st.copper):
        top, bot = z, z - c.thickness_mm
        out.append({"id": c.id, "name": c.name, "kind": c.kind, "top": top, "bot": bot, "mid": (top + bot) / 2})
        z = bot
        if i < len(st.dielectrics):
            z -= st.dielectrics[i].thickness_mm
    return out


def via_model(board: Board, via, antipad: float | None = None, return_pitch: float = 1.0,
              f_max: float = 20e9, out_dir: Path | None = None) -> dict:
    """FastHenry (L, R) + FasterCap 3D (C) -> pi esdeger devresi -> Touchstone, ngspice kontrolu."""
    zl = _z_levels(board)
    ids = [z["id"] for z in zl]
    ia, ib = sorted((ids.index(via.from_layer), ids.index(via.to_layer)))
    antipad = antipad or (via.diameter + 0.3)
    planes = [i for i, z in enumerate(zl) if z["kind"] == "plane"]
    ref1 = min((p for p in planes if p > ia), default=None)              # ust izin referansi
    below_b = [p for p in planes if p > ib]
    above_b = [p for p in planes if ia < p < ib]
    ref2 = below_b[0] if below_b else (above_b[-1] if above_b else None)
    if ref1 is None or ref2 is None:
        raise ValueError("Via icin referans duzlemi bulunamadi")
    z_top, z_end = zl[ia]["mid"], zl[ib]["mid"]
    res = {"net": via.net, "from": via.from_layer, "to": via.to_layer, "drill": via.hole, "pad": via.diameter,
           "antipad": antipad, "return_pitch": return_pitch,
           "assumptions": "antipad = pad + 0.3 mm ve donus via'si 1.0 mm uzakta (kart verisinde yok)"}

    # FastHenry: gecis dongusu, iz uclari ayri hesaplanip cikarilir
    lead = 0.5
    t0 = time.perf_counter()
    zr = fasthenry.via_transition(z_top=z_top, z_ref1=zl[ref1]["mid"], z_end=z_end, z_ref2=zl[ref2]["mid"],
                                  d=via.hole, antipad=antipad, return_pitch=return_pitch, lead=lead,
                                  f=(1e9, 1e9, 1))
    l_tot, r_tot = zr.at(1e9)
    w_top = min((t.width for t in board.tracks_of(via.net) if t.layer == via.from_layer), default=0.15)
    w_bot = min((t.width for t in board.tracks_of(via.net) if t.layer == via.to_layer), default=0.15)
    m1, _ = _fd2d_mats(board, via.from_layer, w_top, None)
    m2, _ = _fd2d_mats(board, via.to_layer, w_bot, None)
    l_lead = lead * 1e-3 * (float(np.atleast_2d(m1.l)[0, 0]) + float(np.atleast_2d(m2.l)[0, 0])) * 1e9
    l_via = l_tot - l_lead
    res["fasthenry"] = {"l_total_nh": l_tot, "l_leads_nh": l_lead, "l_via_nh": l_via, "r_mohm": r_tot,
                        "seconds": round(time.perf_counter() - t0, 2)}
    h = abs(z_top - z_end)
    # ayni tanimla karsilastirilabilen dogrulama: iki paralel via, altta kisa devre, duzlem yok
    pl = fasthenry.via_pair_loop(h, via.hole, return_pitch, f=(1e9, 1e9, 1)).at(1e9)[0]
    res["fasthenry"]["pair_loop_check_nh"] = pl
    res["analytic_l"] = {"rosa_tube_self_nh": fasthenry.l_self_tube_nh(h, via.hole),
                         "pair_loop_nh": fasthenry.via_pair_loop_nh(h, via.hole, return_pitch),
                         "johnson_nh": fasthenry.via_johnson_nh(h, via.hole)}

    # FasterCap 3D: via (namlu + iki pad) ile tum duzlemler
    t0 = time.perf_counter()
    plane_list = []
    for p in planes:
        if ia < p < ib:
            plane_list.append((zl[p]["mid"], antipad))
        elif p in (ref1, ref2) or abs(p - ia) <= 1 or abs(p - ib) <= 1:
            plane_list.append((zl[p]["mid"], 0.0))
    thick = [(board.stackup.dielectrics[i].thickness_mm, board.stackup.dielectrics[i].er) for i in range(ia, ib)]
    er = sum(t * e for t, e in thick) / sum(t for t, _ in thick)
    cap = fastercap3d.via_capacitance_pf(z_top=z_top, z_end=z_end, d_drill=via.hole, pad=via.diameter,
                                         planes=plane_list, er=er)
    res["fastercap3d"] = dict(cap, er_used=er, seconds=round(time.perf_counter() - t0, 2))
    res["analytic_c"] = {"johnson_pf": fastercap3d.johnson_pad_pf(h, via.diameter, antipad, er)}

    c_via = cap["c_via_gnd_pf"] * 1e-12
    pi = ng.ViaPi(l=max(l_via, 0.0) * 1e-9, c1=c_via / 2, c2=c_via / 2, r=r_tot * 1e-3)
    res["pi"] = {"l_nh": pi.l * 1e9, "c_total_pf": c_via * 1e12, "r_mohm": pi.r * 1e3}

    f = np.linspace(10e6, f_max, 401)
    S_np = ng.s_params([pi], f)
    # ngspice AC ile ayni pi devresi
    deck = ["* via pi S-param", "V1 src 0 AC 1", "Rs src n0 50",
            *ng._spice_elems([pi], "n0", "v")[0], "Rl nv1 0 50"]
    ac = ng.run_deck("\n".join(deck), ["v(n0)", "v(nv1)"], f"ac lin {len(f)} {f[0]:g} {f[-1]:g}")
    s11_ng = 2 * ac["v(n0)"] - 1
    s21_ng = 2 * ac["v(nv1)"]
    res["ngspice_vs_skrf"] = {"max_abs_s11_diff": float(np.max(np.abs(s11_ng - S_np[:, 0, 0]))),
                              "max_abs_s21_diff": float(np.max(np.abs(s21_ng - S_np[:, 1, 0])))}
    idx = {g: int(np.argmin(np.abs(f - g * 1e9))) for g in (5, 10, 20) if g * 1e9 <= f_max}
    res["s_db"] = {f"{g}GHz": {"s11": float(20 * np.log10(abs(S_np[i, 0, 0]))), "s21": float(20 * np.log10(abs(S_np[i, 1, 0])))}
                   for g, i in idx.items()}
    if out_dir:
        ntw = ng.to_network([pi], f, name=f"via_{via.net}")
        path = Path(out_dir) / f"via_{via.net}.s2p"
        ntw.write_touchstone(str(path.with_suffix("")))
        res["touchstone"] = path.name
    res["_pi"] = pi
    res["_levels"] = (zl, ia, ib, ref1, ref2)
    return res


def openems_via_check(board: Board, vres: dict, out_dir: Path, python: str) -> dict:
    """Ayni via'yi openEMS ile 3D cozer ve devre modeliyle karsilastirir (yalniz
    ust katman -> ic katman, ic katmanin altinda duzlem olan durum)."""
    from .solvers import openems_via as ov
    zl, ia, ib, ref1, ref2 = vres["_levels"]
    st = board.stackup
    if not (ia == 0 and ref1 == 1 and ref2 == ib + 1 and ib >= 2):
        return {"skipped": "openEMS via betigi su an yalniz ust katman -> ic katman gecisini kuruyor"}
    g = ov.ViaGeom(h_bot=st.dielectrics[ib].thickness_mm, er_bot=st.dielectrics[ib].er,
                   t_in=st.copper[ib].thickness_mm,
                   h_mid=sum(st.dielectrics[k].thickness_mm for k in range(1, ib)) +
                   sum(st.copper[k].thickness_mm for k in range(2, ib)),
                   er_mid=st.dielectrics[ib - 1].er, t_plane=st.copper[1].thickness_mm,
                   h_top=st.dielectrics[0].thickness_mm, er_top=st.dielectrics[0].er,
                   drill=vres["drill"], pad=vres["pad"], antipad=vres["antipad"],
                   return_pitch=vres["return_pitch"])
    w_top = min((t.width for t in board.tracks_of(vres["net"]) if t.layer == vres["from"]), default=0.15)
    w_in = min((t.width for t in board.tracks_of(vres["net"]) if t.layer == vres["to"]), default=0.15)
    g.w_top, g.w_in = w_top, w_in
    t0 = time.perf_counter()
    r = ov.run(g, out_dir / f"openems_via_{vres['net']}", python=python)
    secs = time.perf_counter() - t0
    ms = fd2d.solve(fd2d.microstrip_section(g.w_top, g.h_top, 0.002, g.er_top))
    sl = fd2d.solve(fd2d.stripline_section(g.w_in, g.h_bot, g.t_in + g.h_mid, 0.002, g.er_bot, g.er_mid))
    l1 = ng.Line(l=float(np.atleast_2d(ms.l)[0, 0]), c=float(np.atleast_2d(ms.c)[0, 0]), length=g.lead * 1e-3)
    l2 = ng.Line(l=float(np.atleast_2d(sl.l)[0, 0]), c=float(np.atleast_2d(sl.c)[0, 0]), length=g.lead * 1e-3)
    f = r["f"]
    S_via = ng.s_params([l1, vres["_pi"], l2], f)
    S_line = ng.s_params([l1, l2], f)
    out = {"cells": r["cells"], "seconds": round(secs, 1), "lead_mm": g.lead}
    for g_ in (2, 5, 10, 20):
        i = int(np.argmin(np.abs(f - g_ * 1e9)))
        db = lambda x: float(20 * np.log10(abs(x)))
        out[f"{g_}GHz"] = {
            "s21_openems_db": db(r["s21"][i]), "s21_model_db": db(S_via[i, 1, 0]), "s21_lines_only_db": db(S_line[i, 1, 0]),
            "s11_openems_db": db(r["s11"][i]), "s11_model_db": db(S_via[i, 0, 0]), "s11_lines_only_db": db(S_line[i, 0, 0]),
            "lost_power_pct": float(100 * (1 - abs(r["s11"][i]) ** 2 - abs(r["s21"][i]) ** 2))}
    try:
        ov.to_network(r, name=f"via_{vres['net']}_openems").write_touchstone(
            str(out_dir / f"via_{vres['net']}_openems"))
        out["touchstone"] = f"via_{vres['net']}_openems.s2p"
    except Exception as e:                               # pragma: no cover
        out["touchstone_error"] = str(e)[:200]
    _plot_openems(out_dir / f"via_{vres['net']}_openems.png", f, r, S_via, S_line)
    out["png"] = f"via_{vres['net']}_openems.png"
    return out


def _plot_openems(path, f, r, S_via, S_line):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.6))
    for k, (lbl, oe, i) in enumerate((("S11 dB", r["s11"], 0), ("S21 dB", r["s21"], 1))):
        ax[k].plot(f / 1e9, 20 * np.log10(np.abs(oe)), label="openEMS 3D")
        ax[k].plot(f / 1e9, 20 * np.log10(np.abs(S_via[:, i, 0])), label="hat + via modeli")
        ax[k].plot(f / 1e9, 20 * np.log10(np.abs(S_line[:, i, 0])), ":", label="yalniz hat")
        ax[k].set_title(lbl); ax[k].set_xlabel("GHz"); ax[k].grid(alpha=0.3)
    ax[0].legend()
    fig.tight_layout(); fig.savefig(path, dpi=100); plt.close(fig)


# --------------------------------------------------------------------------- PDN
def pdn_check(board: Board, pdn: dict, out_dir: Path) -> dict:
    st = board.stackup
    zl = _z_levels(board)
    ids = [c.id for c in st.copper]
    names = {c.name: c.id for c in st.copper}
    pw = ids.index(names.get(pdn["power_plane"], pdn["power_plane"]))
    gd = ids.index(names.get(pdn["ground_plane"], pdn["ground_plane"]))
    lo, hi = sorted((pw, gd))
    d = sum(st.dielectrics[k].thickness_mm for k in range(lo, hi)) + sum(st.copper[k].thickness_mm for k in range(lo + 1, hi))
    er = sum(st.dielectrics[k].thickness_mm * st.dielectrics[k].er for k in range(lo, hi)) / \
        sum(st.dielectrics[k].thickness_mm for k in range(lo, hi))
    xs = [v for t in board.tracks for v in (t.x1, t.x2)] + [v.x for v in board.vias]
    ys = [v for t in board.tracks for v in (t.y1, t.y2)] + [v.y for v in board.vias]
    W, H = pdn.get("board_mm") or (max(xs) - min(xs) + 10, max(ys) - min(ys) + 10)
    c_plane = EPS0 * er * (W * H * 1e-6) / (d * 1e-3)
    # FastHenry: kondansator montaj + duzlem yayilma enduktansi (kondansator yuzeyi -> IC)
    side = pdn.get("cap_side", "bottom")
    surf = zl[-1]["mid"] if side == "bottom" else zl[0]["mid"]
    t0 = time.perf_counter()
    lm = fasthenry.plane_path(size=(W, H), z_pwr=zl[pw]["mid"],
                              z_gnd=zl[gd]["mid"], cap_xy=(W * 0.3, H / 2), cap_pitch=pdn.get("cap_via_pitch_mm", 1.0),
                              ic_xy=(W * 0.7, H / 2), via_d=pdn.get("cap_via_drill_mm", 0.3), z_top=surf,
                              seg=pdn.get("plane_seg", 30), f=(1e6, 1e8, 1))
    l_mount, r_mount = lm.at(1e8)
    fh_secs = time.perf_counter() - t0
    spread_an = fasthenry.plane_pair_spreading_nh(d, W * 0.4, 0.15, 0.15)
    caps = [ng.Cap(c=cp["c_f"], esr=cp["esr_ohm"], esl=cp["esl_h"], n=cp.get("n", 1),
                   mount_l=l_mount * 1e-9, name=cp.get("name", "C")) for cp in pdn["caps"]]
    spec = ng.PdnSpec(vrm_r=pdn.get("vrm_r_ohm", 2e-3), vrm_l=pdn.get("vrm_l_h", 20e-9), plane_c=c_plane,
                      caps=caps, f_start=pdn.get("f_start", 1e3), f_stop=pdn.get("f_stop", 1e9))
    z_t = pdn["v"] * pdn["ripple"] / pdn["i_step_a"]
    r = ng.pdn_compare(spec, z_target=z_t, png=str(out_dir / "pdn.png"))
    return {"rail": pdn.get("rail"), "plane_pair": [st.copper[pw].name, st.copper[gd].name], "plane_sep_mm": d,
            "board_mm": [W, H], "plane_c_nf": c_plane * 1e9,
            "fasthenry_mount_spread_nh": l_mount, "fasthenry_r_mohm": r_mount, "fasthenry_seconds": round(fh_secs, 2),
            "analytic_spread_nh": spread_an, "z_target_ohm": z_t, "z_max_ohm": r["z_max"], "f_at_z_max_hz": r["f_at_z_max"],
            "passes": r["passes"], "violation_band_hz": r["violation_band_hz"],
            "ngspice_vs_numpy_max_rel": r["max_rel_diff"], "png": "pdn.png"}


# --------------------------------------------------------------------------- ana akis
def run(board: Board, rules: Rules, out_dir: str | Path, pdn: dict | None = None, bitrate: float = 3.2e9,
        openems_python: str | None = None, fc_budget_s: float = 120.0, antipad: float | None = None,
        return_pitch: float = 1.0) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    t_all = time.perf_counter()
    res: dict = {"tools": {k: extools.version(k) for k in ("fastercap", "fasthenry", "ngspice")}}
    rise = rules.rise_time_ps * 1e-12

    sections = collect_sections(board, rules)
    res["sections"] = section_table(board, sections, fc_budget_s)

    # ngspice: kuplajli bolumlerde crosstalk (CPL), fd2d L/C matrisleriyle
    xt = []
    for sec in sections:
        if sec["s"] is None:
            continue
        m, _ = _fd2d_mats(board, sec["layer"], sec["w"], sec["s"])
        x = ng.crosstalk_compare(m.l, m.c, sec["length"] * 1e-3, rise=rise)
        xt.append({"nets": sec["nets"], "layer": sec["layer"], "length_mm": sec["length"],
                   **{k: float(v) for k, v in x.items() if not isinstance(v, np.ndarray) and k != "td_s"},
                   "d_next_ng_vs_formula_pct": pct(x["next_ngspice"], x["next_formula"]),
                   "d_next_ng_vs_numpy_pct": pct(x["next_ngspice"], x["next_numpy"]),
                   "d_fext_ng_vs_numpy_pct": pct(x["fext_ngspice"], x["fext_numpy"])})
    res["crosstalk"] = xt

    # via'lar
    vias, done = [], set()
    for v in board.vias:
        key = (v.from_layer, v.to_layer, v.hole, v.diameter)
        if key in done:
            continue
        done.add(key)
        vr = via_model(board, v, antipad=antipad, return_pitch=return_pitch, out_dir=out)
        if openems_python:
            try:
                vr["openems"] = openems_via_check(board, vr, out, openems_python)
            except Exception as e:                       # pragma: no cover
                vr["openems"] = {"error": str(e)[-500:]}
        vias.append(vr)

    # kanal: via'li ilk net icin TDR ve goz
    ch = {}
    if board.vias:
        v = board.vias[0]
        segs = {g.layer: g for g in geometry.group_segments(board, v.net)}
        if v.from_layer in segs and v.to_layer in segs:
            a, b = segs[v.from_layer], segs[v.to_layer]
            pi = vias[0]["_pi"]
            la = _line(board, a.layer, a.width, a.length, bitrate / 2)
            lb = _line(board, b.layer, b.width, b.length, bitrate / 2)
            tdr = ng.tdr_compare([ng.Line(la.l, la.c, la.length), pi, ng.Line(lb.l, lb.c, lb.length)])
            ch["net"] = v.net
            ch["tdr"] = {k: tdr[k] for k in ("max_abs_diff_ohm", "rms_diff_ohm", "z_min", "z_max")}
            _plot_tdr(out / "tdr.png", tdr)
            ch["tdr"]["png"] = "tdr.png"
            ey = ng.eye_compare([la, pi, lb], bitrate, png=str(out / "eye.png"))
            ch["eye"] = ey | {"png": "eye.png"}
            ch["eye"]["d_height_pct"] = pct(ey["ngspice"]["eye_height"], ey["numpy"]["eye_height"])
            ntw = ng.to_network([la, pi, lb], np.linspace(10e6, 20e9, 401), name=f"kanal_{v.net}")
            ntw.write_touchstone(str(out / f"kanal_{v.net}"))
            ch["touchstone"] = f"kanal_{v.net}.s2p"
    res["channel"] = ch

    if pdn:
        res["pdn"] = pdn_check(board, pdn, out)

    for vr in vias:
        vr.pop("_pi", None); vr.pop("_levels", None)
    res["vias"] = vias
    res["seconds"] = round(time.perf_counter() - t_all, 1)
    (out / "emcheck.json").write_text(json.dumps(res, indent=1, default=_json))
    (out / "EMCHECK.md").write_text(markdown(res))
    return res


def _json(o):
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, tuple):
        return list(o)
    return str(o)


def _plot_tdr(path, tdr):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6.5, 3.4))
    ax.plot(tdr["t"] * 1e9, tdr["z_ngspice"], label="ngspice")
    ax.plot(tdr["t"] * 1e9, tdr["z_numpy"], "--", label="numpy/skrf")
    ax.set_xlabel("ns"); ax.set_ylabel("Z (ohm)"); ax.grid(alpha=0.3); ax.legend()
    fig.tight_layout(); fig.savefig(path, dpi=100); plt.close(fig)


def _f(x, nd=2, suf=""):
    if x is None:
        return "yok"
    if isinstance(x, float):
        return f"{x:.{nd}f}{suf}"
    return str(x)


def _verdict(p: dict) -> str:
    if p["passes"]:
        return "hedefin altinda"
    lo, hi = p["violation_band_hz"]
    return f"hedef {lo / 1e6:.1f}-{hi / 1e6:.0f} MHz bandinda asiliyor"


def markdown(res: dict) -> str:
    L = ["# EM capraz kontrol", "", "Araclar: " + ", ".join(f"{k}: {v or 'yok'}" for k, v in res["tools"].items()), ""]
    L += ["## Kesitler (fd2d referans, lehim maskesiz)", "",
          "| Katman | w/s mm | Netler | Z0 fd2d | Z0 analitik (%) | Z0 FasterCap (%) | eeff fd2d | eeff FC (%) | Zdiff fd2d | Zdiff FC (%) | NEXT fd2d | NEXT FC (%) |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in res["sections"]:
        fd, an, fc = r["fd2d"], r["analytic"], r["fastercap"] or {}
        ws = f"{r['w']:.3f}" + (f"/{r['s']:.3f}" if r["s"] else "")
        L.append(f"| {r['layer']} | {ws} | {', '.join(r['nets'][:3])} | {_f(fd['z0'])} | {_f(an['z0'])} ({_f(r['d_z0_analytic_pct'], 1)}) | "
                 f"{_f(fc.get('z0'))} ({_f(r['d_z0_fastercap_pct'], 1)}) | {_f(fd['eps_eff'], 3)} | {_f(fc.get('eps_eff'), 3)} ({_f(r['d_eps_eff_fastercap_pct'], 1)}) | "
                 f"{_f(fd.get('z_diff'))} | {_f(fc.get('z_diff'))} ({_f(r['d_z_diff_fastercap_pct'], 1)}) | "
                 f"{_f(fd.get('next_coeff'), 4)} | {_f(fc.get('next_coeff'), 4)} ({_f(r['d_next_coeff_fastercap_pct'], 1)}) |")
    masks = [r for r in res["sections"] if r.get("fd2d_with_mask")]
    if masks:
        L += ["", "Lehim maskesiyle fd2d (analizde kullanilan): " + ", ".join(
            f"{r['layer']} {r['w']:.3f} -> {r['fd2d_with_mask']['z0']:.2f} ohm" for r in masks)]
    if res["crosstalk"]:
        L += ["", "## Crosstalk zaman domeni (ngspice CPL, 0.5 V gelen dalga)", "",
              "| Netler | Paralel mm | NEXT ngspice V | NEXT numpy V | NEXT formul V | FEXT ngspice V | FEXT numpy V | FEXT formul V |",
              "|---|---|---|---|---|---|---|---|"]
        for x in res["crosstalk"]:
            L.append(f"| {' / '.join(x['nets'])} | {x['length_mm']:.1f} | {x['next_ngspice']:.4f} | {x['next_numpy']:.4f} | {x['next_formula']:.4f} | "
                     f"{x['fext_ngspice']:.4f} | {x['fext_numpy']:.4f} | {x['fext_formula']:.4f} |")
    for v in res["vias"]:
        fh, fc = v["fasthenry"], v["fastercap3d"]
        L += ["", f"## Via {v['net']} ({v['from']} -> {v['to']}, delik {v['drill']} mm, pad {v['pad']} mm, antipad {v['antipad']} mm)", "",
              f"Varsayim: {v['assumptions']}.", "",
              "| Buyukluk | FastHenry / FasterCap | Analitik | Fark |", "|---|---|---|---|",
              f"| Iki via dongusu, duzlemsiz (ayni tanim) | {fh['pair_loop_check_nh']:.3f} nH | 2(Lp-M) {v['analytic_l']['pair_loop_nh']:.3f} nH | {_f(pct(fh['pair_loop_check_nh'], v['analytic_l']['pair_loop_nh']), 1)} % |",
              f"| Gecis dongu L, duzlemler + donus via'si (iz uclari cikarilmis) | {fh['l_via_nh']:.3f} nH | formulu yok | |",
              f"| Namlu oz L (Rosa) | | {v['analytic_l']['rosa_tube_self_nh']:.3f} nH | |",
              f"| Johnson pratik L | | {v['analytic_l']['johnson_nh']:.3f} nH | |",
              f"| R (1 GHz, DC'ye yakin) | {fh['r_mohm']:.2f} mohm | | |",
              f"| Via-toprak C | {fc['c_via_gnd_pf']:.3f} pF | Johnson {v['analytic_c']['johnson_pf']:.3f} pF | {_f(pct(fc['c_via_gnd_pf'], v['analytic_c']['johnson_pf']), 1)} % |",
              "", f"Pi modeli: L {v['pi']['l_nh']:.3f} nH, C {v['pi']['c_total_pf']:.3f} pF (iki yarim). "
              f"ngspice ile scikit-rf S-parametre farki: S11 {v['ngspice_vs_skrf']['max_abs_s11_diff']:.1e}, S21 {v['ngspice_vs_skrf']['max_abs_s21_diff']:.1e}. "
              f"Touchstone: {v.get('touchstone')}"]
        oe = v.get("openems")
        if oe and "error" not in oe and "skipped" not in oe:
            L += ["", f"openEMS 3D ({oe['cells']} hucre, {oe['seconds']} s), {oe['lead_mm']} mm iz + via + {oe['lead_mm']} mm iz:", "",
                  "| f | S21 openEMS | S21 model | S21 yalniz hat | S11 openEMS | S11 model | S11 yalniz hat | kayip guc % |", "|---|---|---|---|---|---|---|---|"]
            for k in ("2GHz", "5GHz", "10GHz", "20GHz"):
                o = oe[k]
                L.append(f"| {k} | {o['s21_openems_db']:.2f} | {o['s21_model_db']:.2f} | {o['s21_lines_only_db']:.2f} | {o['s11_openems_db']:.1f} | "
                         f"{o['s11_model_db']:.1f} | {o['s11_lines_only_db']:.1f} | {o['lost_power_pct']:.1f} |")
        elif oe:
            L += ["", f"openEMS: {oe.get('error') or oe.get('skipped')}"]
    ch = res.get("channel") or {}
    if ch:
        L += ["", f"## Kanal {ch['net']} (iz + via + iz)", "",
              f"TDR ngspice ile numpy: en buyuk fark {ch['tdr']['max_abs_diff_ohm']:.2f} ohm, rms {ch['tdr']['rms_diff_ohm']:.3f} ohm; "
              f"Z aralik ngspice {ch['tdr']['z_min'][0]:.1f}-{ch['tdr']['z_max'][0]:.1f} ohm.",
              f"PRBS7 goz ({ch['eye']['bitrate'] / 1e9:.1f} Gb/s): yukseklik ngspice {ch['eye']['ngspice']['eye_height']:.3f} V, "
              f"numpy {ch['eye']['numpy']['eye_height']:.3f} V ({_f(ch['eye']['d_height_pct'], 2)} %); genislik {ch['eye']['ngspice']['eye_width_ui']:.2f} UI."]
    p = res.get("pdn")
    if p:
        L += ["", f"## PDN {p['rail']} ({p['plane_pair'][0]}/{p['plane_pair'][1]}, {p['plane_sep_mm']:.3f} mm)", "",
              f"Duzlem C {p['plane_c_nf']:.3f} nF; FastHenry montaj+yayilma L {p['fasthenry_mount_spread_nh']:.3f} nH "
              f"(analitik yayilma {p['analytic_spread_nh']:.3f} nH, {_f(pct(p['fasthenry_mount_spread_nh'], p['analytic_spread_nh']), 1)} %).",
              f"Hedef {p['z_target_ohm'] * 1e3:.0f} mohm; en yuksek |Z| {p['z_max_ohm'] * 1e3:.0f} mohm @ {p['f_at_z_max_hz'] / 1e6:.0f} MHz; "
              f"{_verdict(p)}. "
              f"ngspice ile numpy en buyuk bagil fark {p['ngspice_vs_numpy_max_rel']:.1e}."]
    L += ["", f"Toplam sure {res['seconds']} s."]
    return "\n".join(L) + "\n"
