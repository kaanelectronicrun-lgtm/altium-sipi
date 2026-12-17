"""Analiz tipleri ve secimi.

Her analiz bir anahtarla secilir. Hafif analizler saniyeler icinde biter ve canli modda
(dosya izleme, Altium'da StartLive) kendiliginden calisir. Agir analizler harici arac ister
ve yalniz istenince calisir.

  si         Sinyal butunlugu: empedans, diferansiyel cift, crosstalk, TDR, S-parametre
  via        Via gecisleri: analitik L/C, pi modeli, S-parametre (5 GHz'e kadar)
  eye        Goz diyagrami: PRBS7, kayipsiz hat + via modeli (numpy)
  pdn        PDN empedans profili ve hedef empedans (pdn.json gerekli)
  emc        EMC on kontrolu: referans degisimi, dis katmanda hizli hat, diferansiyel cift kaymasi
  circuit    Devre analizi: goz, TDR, crosstalk, PDN ve overshoot simulasyonu. Motor: ngspice ya da
             numpy (secilebilir; ngspice yoksa numpy ile devam eder). Bkz. circuit.py
  parasitic  Parazitik cikarim: FasterCap (kesit C) ve FastHenry2 (via, PDN L). Agir.
  fullwave   Tam dalga: openEMS. Cok agir, varsayilan kapali.

Sonuclar results.json icine "extra" anahtari altinda ve PDN/EMC bulgulari "violations"
listesine eklenir; panel ve rapor ayni dosyadan okur.

IR drop yapilmiyor: Altium disa aktarimi duzlem sekillerini (polygon/split) yazmiyor.
"""
from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .model import Board, Rules

C0 = 299792458.0


@dataclass(frozen=True)
class Analysis:
    key: str
    label: str
    weight: str          # hafif | orta | agir
    default: bool        # "sipi analyze" varsayilani
    live: bool           # canli modda kendiliginden


ANALYSES: dict[str, Analysis] = {a.key: a for a in [
    Analysis("si", "Sinyal bütünlüğü (empedans, çift, crosstalk, TDR, S-parametre)", "hafif", True, True),
    Analysis("via", "Via geçişleri (analitik pi modeli, 5 GHz'e kadar)", "hafif", True, True),
    Analysis("eye", "Göz diyagramı (PRBS7)", "orta", True, False),
    Analysis("pdn", "PDN empedans profili (pdn.json gerekli)", "hafif", True, True),
    Analysis("emc", "EMC ön kontrol", "hafif", True, True),
    Analysis("circuit", "Devre analizi: göz, TDR, crosstalk, PDN, overshoot (ngspice/numpy)", "orta", False, False),
    Analysis("parasitic", "Parazitik çıkarım (FasterCap, FastHenry2)", "ağır", False, False),
    Analysis("fullwave", "Tam dalga (openEMS)", "ağır", False, False),
]}
HEAVY = tuple(k for k, a in ANALYSES.items() if a.weight == "ağır")
CONFIG_NAME = "sipi_analyses.json"


def default_set(live: bool = False) -> list[str]:
    return [k for k, a in ANALYSES.items() if (a.live if live else a.default)]


def parse(spec: str | None, live: bool = False) -> list[str]:
    """'si,pdn' / 'all' / 'light' / None -> anahtar listesi (sirali)."""
    if not spec:
        return default_set(live)
    spec = spec.strip().lower()
    if spec in ("all", "hepsi"):
        return list(ANALYSES)
    if spec in ("light", "hafif"):
        return [k for k, a in ANALYSES.items() if a.weight != "ağır"]
    keys = [s.strip() for s in spec.split(",") if s.strip()]
    bad = [k for k in keys if k not in ANALYSES]
    if bad:
        raise ValueError(f"Bilinmeyen analiz: {', '.join(bad)}. Secenekler: {', '.join(ANALYSES)}")
    return [k for k in ANALYSES if k in keys]


# --------------------------------------------------------------------------- yapilandirma dosyasi
def load_config(folder: Path) -> dict:
    """Panelin yazdigi secim: {"enabled": [...], "heavy_seq": int, "heavy": [...], "engine": "auto|ngspice|numpy"}."""
    p = Path(folder) / CONFIG_NAME
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_config(folder: Path, cfg: dict) -> Path:
    p = Path(folder) / CONFIG_NAME
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
    return p


def find_pdn(board_path: Path | None, explicit: str | None = None) -> dict | None:
    """PDN tanimi: --pdn, yoksa kartin yanindaki pdn.json ya da <kart>.pdn.json."""
    cands = []
    if explicit:
        cands.append(Path(explicit))
    if board_path:
        bp = Path(board_path)
        cands += [bp.parent / (bp.name.replace(".sipi.json", "") + ".pdn.json"), bp.parent / "pdn.json"]
    for c in cands:
        if c.is_file():
            return json.loads(c.read_text(encoding="utf-8"))
    return None


# --------------------------------------------------------------------------- yardimcilar
def _z_levels(board: Board) -> list[dict]:
    from .emcheck import _z_levels as zl
    return zl(board)


def _ref_planes(board: Board) -> dict[str, list[str]]:
    """Her sinyal katmani icin en yakin ust ve alt duzlem katmani (id)."""
    zl = _z_levels(board)
    planes = [i for i, z in enumerate(zl) if z["kind"] == "plane"]
    out = {}
    for i, z in enumerate(zl):
        up = max((p for p in planes if p < i), default=None)
        dn = min((p for p in planes if p > i), default=None)
        out[z["id"]] = [zl[p]["id"] for p in (up, dn) if p is not None]
    return out


def _is_gnd(name: str, rules: Rules) -> bool:
    import fnmatch
    pats = getattr(rules, "gnd_patterns", None) or ["GND*", "*GND", "*_GND*", "VSS*", "AGND*", "DGND*"]
    return any(fnmatch.fnmatchcase(name.upper(), p.upper()) for p in pats)


# --------------------------------------------------------------------------- via (analitik)
def via_analytic(board: Board, antipad: float | None = None, return_pitch: float = 1.0,
                 f_eval=(1e9, 2.5e9, 5e9)) -> list[dict]:
    from .solvers import fastercap3d, fasthenry
    from .solvers import ngspice as ng
    zl = _z_levels(board)
    ids = [z["id"] for z in zl]
    out, done = [], {}
    for v in board.vias:
        key = (v.from_layer, v.to_layer, round(v.hole, 4), round(v.diameter, 4))
        if key in done:
            done[key]["count"] += 1
            if v.net not in done[key]["nets"] and len(done[key]["nets"]) < 8:
                done[key]["nets"].append(v.net)
            continue
        if v.from_layer not in ids or v.to_layer not in ids:
            continue
        ia, ib = sorted((ids.index(v.from_layer), ids.index(v.to_layer)))
        h = abs(zl[ia]["mid"] - zl[ib]["mid"])
        if h <= 0:
            continue
        ap = antipad or (v.diameter + 0.3)
        thick = [(board.stackup.dielectrics[i].thickness_mm, board.stackup.dielectrics[i].er)
                 for i in range(ia, min(ib, len(board.stackup.dielectrics)))]
        er = (sum(t * e for t, e in thick) / sum(t for t, _ in thick)) if thick else 4.2
        l_nh = fasthenry.via_pair_loop_nh(h, v.hole, return_pitch)
        c_pf = fastercap3d.johnson_pad_pf(h, v.diameter, ap, er)
        pi = ng.ViaPi(l=l_nh * 1e-9, c1=c_pf * 0.5e-12, c2=c_pf * 0.5e-12, r=5e-3)   # ~5 mOhm varil direnci (ngspice icin de gerekli)
        f = np.array(f_eval)
        S = ng.s_params([pi], f)
        s11 = 20 * np.log10(np.maximum(np.abs(S[:, 0, 0]), 1e-12))
        s21 = 20 * np.log10(np.maximum(np.abs(S[:, 1, 0]), 1e-12))
        z_via = math.sqrt(l_nh * 1e-9 / (c_pf * 1e-12)) if c_pf > 0 else float("nan")
        item = {"nets": [v.net], "count": 1, "from": v.from_layer, "to": v.to_layer,
                "drill_mm": v.hole, "pad_mm": v.diameter, "antipad_mm": round(ap, 3),
                "return_pitch_mm": return_pitch, "height_mm": round(h, 3),
                "l_nh": round(l_nh, 3), "c_pf": round(c_pf, 3), "z_via_ohm": round(z_via, 1),
                "s11_db": {f"{x / 1e9:g}GHz": round(float(a), 1) for x, a in zip(f_eval, s11)},
                "s21_db": {f"{x / 1e9:g}GHz": round(float(a), 2) for x, a in zip(f_eval, s21)},
                "_pi": pi, "note": "Analitik (dönüş via'lı döngü L, Johnson pad C); 5 GHz üstünde güvenilmez"}
        done[key] = item
        out.append(item)
    return out


# --------------------------------------------------------------------------- goz
def eye_from_abcd(T: np.ndarray, f: np.ndarray, t: np.ndarray, bitrate: float, n_bits: int,
                  rise: float | None = None, z_src: float = 50.0, z_term: float = 50.0) -> dict:
    from .solvers import ngspice as ng
    ui = 1.0 / bitrate
    rise = rise or 0.3 * ui
    bits = ng.prbs7(n_bits)
    pts = ng._pwl_bits(bits, ui, rise)
    dt = t[1] - t[0]
    H = z_term / (T[:, 0, 0] * z_term + T[:, 0, 1] + z_src * (T[:, 1, 0] * z_term + T[:, 1, 1]))
    x = np.interp(t, [p[0] for p in pts] + [t[-1] + 1], [p[1] for p in pts] + [pts[-1][1]])
    v = ng._freq_to_time(H, x, dt)
    m = ng.eye_metrics(t, v, ui, bits)
    m["eye_height_ideal"] = z_term / (z_src + z_term)
    return m


def eye_numpy(elems, bitrate: float, n_bits: int = 254, rise: float | None = None, dt: float = 2e-12) -> dict:
    """Kayipsiz hat/via elemanlari ile PRBS7 goz (ngspice'siz)."""
    from .solvers import ngspice as ng
    t, f = ng._grid(n_bits / bitrate, dt)
    return eye_from_abcd(ng.abcd(elems, f), f, t, bitrate, n_bits, rise)


def _net_abcd(touchstone: Path, f: np.ndarray) -> np.ndarray:
    """Netin Touchstone'u (kayiplar dahil) -> ABCD, verilen frekanslara. f_max ustu: H = 0."""
    import skrf as rf
    ntw = rf.Network(str(touchstone))
    A = ntw.a
    fm = ntw.f
    T = np.empty((len(f), 2, 2), dtype=complex)
    for i in range(2):
        for j in range(2):
            T[:, i, j] = np.interp(f, fm, A[:, i, j].real) + 1j * np.interp(f, fm, A[:, i, j].imag)
    hi = f > fm[-1]
    T[hi] = np.array([[1e9, 0], [0, 1e9]])          # bandin disi: iletim yok
    return T


def eye_for_nets(results: dict, vias: list[dict], bitrate: float, out_dir: Path | None = None,
                 max_nets: int = 12, n_bits: int = 254, dt: float = 2e-12) -> list[dict]:
    """Her net icin goz: Touchstone (dielektrik + iletken kaybi) ve netteki via'lar (analitik pi)."""
    from .solvers import ngspice as ng
    pi_by_net = {}
    for v in vias:
        for n in v["nets"]:
            pi_by_net.setdefault(n, v["_pi"])
    t, f = ng._grid(n_bits / bitrate, dt)
    out = []
    for n in results.get("nets", [])[:max_nets]:
        segs = n.get("segments") or []
        ts = (Path(out_dir) / n["touchstone"]) if out_dir and n.get("touchstone") else None
        if ts is not None and ts.is_file():
            T = _net_abcd(ts, f)
            note = "Kayıplar dahil (netin S-parametresi)"
        elif segs:
            T = ng.abcd([ng.Line.from_z0(s["z0"], s["eps_eff"], s["length_mm"] * 1e-3) for s in segs], f)
            note = "Kayıpsız hat"
        else:
            continue
        nv = int(n.get("vias") or 0)
        if nv and n["net"] in pi_by_net:
            Tv = ng.abcd([pi_by_net[n["net"]]] * nv, f)
            T = np.einsum("fij,fjk->fik", T, Tv)
            note += f", {nv} via (analitik)"
        m = eye_from_abcd(T, f, t, bitrate, n_bits)
        out.append({"net": n["net"], "bitrate_gbps": round(bitrate / 1e9, 3),
                    "eye_height_pct": round(100 * m["eye_height"] / m["eye_height_ideal"], 1),
                    "eye_width_ui": round(m["eye_width_ui"], 2), "note": note})
    return out


# --------------------------------------------------------------------------- PDN (analitik)
def pdn_spec(board: Board, pdn: dict) -> dict:
    """pdn.json + stackup -> devre (ngspice.PdnSpec), hedef empedans ve ozet bilgiler."""
    from .solvers import fasthenry
    from .solvers import ngspice as ng
    EPS0 = 8.8541878128e-12
    st = board.stackup
    zl = _z_levels(board)
    ids = [c.id for c in st.copper]
    names = {c.name: c.id for c in st.copper}
    pw = ids.index(names.get(pdn["power_plane"], pdn["power_plane"]))
    gd = ids.index(names.get(pdn["ground_plane"], pdn["ground_plane"]))
    lo, hi = sorted((pw, gd))
    d = sum(st.dielectrics[k].thickness_mm for k in range(lo, hi)) + \
        sum(st.copper[k].thickness_mm for k in range(lo + 1, hi))
    er = sum(st.dielectrics[k].thickness_mm * st.dielectrics[k].er for k in range(lo, hi)) / \
        sum(st.dielectrics[k].thickness_mm for k in range(lo, hi))
    xs = [v for t in board.tracks for v in (t.x1, t.x2)] + [v.x for v in board.vias]
    ys = [v for t in board.tracks for v in (t.y1, t.y2)] + [v.y for v in board.vias]
    W, H = pdn.get("board_mm") or ((max(xs) - min(xs) + 10, max(ys) - min(ys) + 10) if xs else (50, 50))
    c_plane = EPS0 * er * (W * H * 1e-6) / (d * 1e-3)
    side = pdn.get("cap_side", "bottom")
    surf = zl[-1]["mid"] if side == "bottom" else zl[0]["mid"]
    near = min(abs(surf - zl[pw]["mid"]), abs(surf - zl[gd]["mid"]))
    l_mount = fasthenry.via_pair_loop_nh(max(near, 0.05), pdn.get("cap_via_drill_mm", 0.3),
                                         pdn.get("cap_via_pitch_mm", 1.0)) + \
        fasthenry.plane_pair_spreading_nh(d, W * 0.4, 0.15, 0.15)
    caps = [ng.Cap(c=cp["c_f"], esr=cp["esr_ohm"], esl=cp["esl_h"], n=cp.get("n", 1),
                   mount_l=l_mount * 1e-9, name=cp.get("name", "C")) for cp in pdn["caps"]]
    spec = ng.PdnSpec(vrm_r=pdn.get("vrm_r_ohm", 2e-3), vrm_l=pdn.get("vrm_l_h", 20e-9), plane_c=c_plane,
                      caps=caps, f_start=pdn.get("f_start", 1e3), f_stop=pdn.get("f_stop", 1e9))
    z_t = pdn["v"] * pdn["ripple"] / pdn["i_step_a"]
    return {"spec": spec, "z_target": z_t, "rail": pdn.get("rail"), "plane_pair": [st.copper[pw].name, st.copper[gd].name],
            "plane_sep_mm": d, "board_mm": [W, H], "plane_c": c_plane, "mount_l_nh": l_mount}


def pdn_analytic(board: Board, pdn: dict) -> dict:
    from .solvers import ngspice as ng
    ps = pdn_spec(board, pdn)
    spec, z_t, c_plane, l_mount = ps["spec"], ps["z_target"], ps["plane_c"], ps["mount_l_nh"]
    d = ps["plane_sep_mm"]
    W, H = ps["board_mm"]
    f = np.logspace(math.log10(spec.f_start), math.log10(spec.f_stop), 241)
    z = np.abs(ng.pdn_numpy(spec, f))
    over = f[z > z_t]
    i = int(np.argmax(z))
    return {"rail": pdn.get("rail"), "plane_pair": ps["plane_pair"],
            "plane_sep_mm": round(d, 3), "board_mm": [round(W, 1), round(H, 1)],
            "plane_c_nf": round(c_plane * 1e9, 3), "mount_l_nh": round(l_mount, 3),
            "z_target_mohm": round(z_t * 1e3, 1), "z_max_mohm": round(float(z[i]) * 1e3, 1),
            "f_at_z_max_mhz": round(float(f[i]) / 1e6, 2), "passes": bool(len(over) == 0),
            "violation_band_mhz": [round(float(over.min()) / 1e6, 2), round(float(over.max()) / 1e6, 2)]
            if len(over) else None,
            "profile": {"f_hz": [float(x) for x in f[::4]], "z_ohm": [float(x) for x in z[::4]]},
            "note": "Analitik montaj L; IR drop yok (düzlem şekli dışa aktarılmıyor)"}


# --------------------------------------------------------------------------- EMC on kontrol
def emc_precheck(board: Board, rules: Rules, results: dict, targets: list[str] | None = None,
                 return_radius_mm: float = 1.0) -> list[dict]:
    """Kural tabanli EMC on kontrolu. Olcum degil; tasarim incelemesinde bakilacak yerleri gosterir."""
    findings: list[dict] = []
    nets = targets if targets is not None else [n["net"] for n in results.get("nets", [])]
    nets = [n for n in nets if not _is_gnd(n, rules)]
    refs = _ref_planes(board)
    gnd_vias = [v for v in board.vias if _is_gnd(v.net, rules)]
    copper = board.stackup.copper
    outer = {copper[0].id, copper[-1].id} if copper else set()
    tr = rules.rise_time_ps * 1e-12

    # 1) referans duzlemi degisen via'nin yaninda donus (GND) via'si yok
    for v in board.vias:
        if v.net not in nets:
            continue
        ra, rb = set(refs.get(v.from_layer, [])), set(refs.get(v.to_layer, []))
        if not ra or not rb or ra & rb:
            continue
        near = min((math.hypot(g.x - v.x, g.y - v.y) for g in gnd_vias), default=float("inf"))
        if near > return_radius_mm:
            findings.append({"type": "emc", "net": v.net, "nets": [v.net], "layer": f"{v.from_layer}->{v.to_layer}",
                             "value": round(near, 2) if near != float("inf") else None, "target": return_radius_mm,
                             "message": f"{v.net}: via ({v.x:.2f}, {v.y:.2f}) referans düzlemini değiştiriyor, "
                                        f"{return_radius_mm:g} mm içinde dönüş (GND) via'sı yok"})
    # 2) hizli netin dis katmanda elektriksel olarak uzun kosusu (yukselme boyunun yarisindan uzun)
    for n in results.get("nets", []):
        if n["net"] not in nets:
            continue
        ms = [s for s in n.get("segments", []) if s.get("kind") == "microstrip"]
        L = sum(s["length_mm"] for s in ms)
        if not ms or tr <= 0:
            continue
        ee = sum(s["eps_eff"] * s["length_mm"] for s in ms) / L
        l_crit = 0.5 * tr * C0 / math.sqrt(ee) * 1e3
        if L > l_crit:
            findings.append({"type": "emc", "net": n["net"], "nets": [n["net"]], "layer": "dış katman",
                             "value": round(L, 1), "target": round(l_crit, 1),
                             "message": f"{n['net']}: dış katmanda {L:.1f} mm, yükselme süresi {rules.rise_time_ps:g} ps "
                                        f"için sınır {l_crit:.0f} mm; ışımayı azaltmak için iç katmana almayı düşünün"})
    # 3) diferansiyel cift kaymasi -> ortak mod
    for p in results.get("diff_pairs", []):
        skew_ps = p.get("skew_mm", 0) * math.sqrt(p.get("eps_odd") or 3.5) / C0 * 1e9
        if tr > 0 and skew_ps * 1e-12 > 0.1 * tr:
            findings.append({"type": "emc", "net": f"{p['pos']}/{p['neg']}", "nets": [p["pos"], p["neg"]],
                             "layer": p.get("layer", ""), "value": round(skew_ps, 1), "target": round(0.1 * tr * 1e12, 1),
                             "message": f"{p['pos']}/{p['neg']}: boy farkı {p['skew_mm']:.2f} mm ≈ {skew_ps:.1f} ps, "
                                        f"yükselme süresinin %10'unu aşıyor; ortak mod ışıması artar"})
    return findings


# --------------------------------------------------------------------------- ozet (panel ve rapor)
def extra_html(results: dict) -> str:
    """Via, goz, PDN, EMC ve agir analiz sonuclari (HTML)."""
    ex = results.get("extra", {})
    an = results.get("analyses", {})
    L = []
    if an:
        L.append("<b>Çalışan analizler:</b> " + ", ".join(
            f"{k} {t:g} s" for k, t in an.get("seconds", {}).items()))
    if ex.get("via"):
        L.append("<b>Via</b> (analitik, 5 GHz üstünde güvenilmez)")
        for v in ex["via"]:
            L.append(f"&nbsp;&nbsp;{v['from']}→{v['to']} ×{v['count']}: L {v['l_nh']:.3f} nH, C {v['c_pf']:.3f} pF, "
                     f"Z {v['z_via_ohm']:.0f} Ω, S11 {v['s11_db'].get('5GHz', '-')} dB @ 5 GHz")
    if ex.get("eye"):
        L.append("<b>Göz</b>")
        for e in ex["eye"]:
            L.append(f"&nbsp;&nbsp;{e['net']}: %{e['eye_height_pct']:.0f}, {e['eye_width_ui']:.2f} UI @ {e['bitrate_gbps']:g} Gb/s")
    pdn = ex.get("pdn")
    if pdn:
        if pdn.get("error"):
            L.append(f"<b>PDN</b>: {pdn['error']}")
        else:
            ok = "hedefin altında" if pdn["passes"] else (
                f'<span style="color:#fca5a5">{pdn["violation_band_mhz"][0]:g}-{pdn["violation_band_mhz"][1]:g} MHz aşıyor</span>')
            L.append(f"<b>PDN {pdn['rail']}</b> ({'/'.join(pdn['plane_pair'])}): hedef {pdn['z_target_mohm']:g} mΩ, "
                     f"en yüksek {pdn['z_max_mohm']:g} mΩ @ {pdn['f_at_z_max_mhz']:g} MHz, {ok}")
    if ex.get("circuit"):
        from .circuit import html as circuit_html
        L.append(circuit_html(ex["circuit"]))
    if "emc" in ex:
        L.append(f"<b>EMC ön kontrol</b>: {len(ex['emc'])} bulgu (İhlaller sekmesinde)")
    for k in HEAVY:
        if k in ex:
            h = ex[k]
            L.append(f"<b>{ANALYSES[k].label}</b>: " + (f"tamam, {h.get('md', '')}" if h.get("ok") else h.get("error", "")))
    return "<br>".join(L) or "Ek analiz sonucu yok."


# --------------------------------------------------------------------------- agir analizler
def run_heavy(board: Board, rules: Rules, out_dir: Path, keys: list[str], pdn: dict | None = None,
              openems_python: str | None = None, log=print) -> dict:
    out: dict = {}
    if "parasitic" in keys:
        from .solvers.extools import ToolMissing
        try:
            from .emcheck import run as emrun
            r = emrun(board, rules, out_dir / "emcheck", pdn=pdn, openems_python=None)
            out["parasitic"] = {"ok": True, "md": "emcheck/EMCHECK.md", "seconds": r.get("seconds")}
        except ToolMissing as e:
            out["parasitic"] = {"ok": False, "error": str(e)}
        except Exception as e:                                   # pragma: no cover
            out["parasitic"] = {"ok": False, "error": f"{type(e).__name__}: {e}"[-400:]}
    if "fullwave" in keys:
        if not openems_python:
            out["fullwave"] = {"ok": False, "error": "openEMS Python yolu verilmedi (--openems-python)"}
        else:
            try:
                from .ems_validate import validate
                s = validate(board, rules, out_dir / "openems", python=openems_python)
                out["fullwave"] = {"ok": True, "md": "openems/dogrulama.md", "rows": len(s.get("rows", []))}
            except Exception as e:                               # pragma: no cover
                out["fullwave"] = {"ok": False, "error": f"{type(e).__name__}: {e}"[-400:]}
    return out


# --------------------------------------------------------------------------- ana akis
def run(board: Board, rules: Rules, out_dir: str | Path, keys: list[str] | None = None,
        pdn: dict | None = None, bitrate: float | None = None, solver: str = "fd2d", jobs: int = 0,
        all_nets: bool = False, cache_dir=None, openems_python: str | None = None,
        antipad: float | None = None, return_pitch: float = 1.0, engine: str | None = "auto",
        priority_nets: list[str] | None = None, log=print) -> dict:
    """Secilen analizleri calistirir, results.json'u yazar ve dondurur.
    engine: devre analizi motoru (auto | ngspice | numpy).
    priority_nets: goz ve devre analizinde once ele alinacak netler. Degisen netler (summary.changed)
    bunlardan hemen sonra gelir; boylece max_nets sinirinda bile canli modda duzenlenen net hesaplanir."""
    from .controller import analyze
    keys = keys or default_set()
    out = Path(out_dir)
    t0 = time.perf_counter()
    if "si" in keys or any(k in keys for k in ("eye", "emc", "circuit")):
        res = analyze(board, rules, out, solver=solver, all_nets=all_nets, jobs=jobs, cache_dir=cache_dir, log=log)
    else:
        res = {"format": "altium-sipi-results/1", "source": board.source, "solver": solver,
               "summary": {"nets": 0, "changed_nets": 0, "diff_pairs": 0, "crosstalk_pairs": 0,
                           "violations": 0, "xs_solved": 0, "xs_cache_hits": 0, "seconds": 0},
               "violations": [], "nets": [], "diff_pairs": [],
               "crosstalk": []}
    timings: dict[str, float] = {"si": res["summary"].get("seconds", 0)}
    first = list(priority_nets or []) + [n for n in res["summary"].get("changed", []) if n not in (priority_nets or [])]
    if first:
        rank = {n: i for i, n in enumerate(first)}
        res_ordered = dict(res, nets=sorted(res.get("nets", []), key=lambda n: rank.get(n["net"], len(rank))))
    else:
        res_ordered = res
    extra: dict = {}
    vias: list[dict] = []
    if any(k in keys for k in ("via", "eye", "circuit")):
        t = time.perf_counter()
        vias = via_analytic(board, antipad=antipad, return_pitch=return_pitch)
        if "via" in keys:
            extra["via"] = [{k: v for k, v in x.items() if not k.startswith("_")} for x in vias]
        timings["via"] = time.perf_counter() - t
    if "eye" in keys:
        t = time.perf_counter()
        br = bitrate or (getattr(rules, "bitrate_gbps", None) or 3.2) * 1e9
        extra["eye"] = eye_for_nets(res_ordered, vias, br, out_dir=out)
        timings["eye"] = time.perf_counter() - t
    if "pdn" in keys:
        if pdn:
            t = time.perf_counter()
            try:
                p = pdn_analytic(board, pdn)
                extra["pdn"] = p
                if not p["passes"]:
                    a, b = p["violation_band_mhz"]
                    res["violations"].append({
                        "type": "pdn", "net": p["rail"] or "PDN", "nets": [p["rail"]] if p["rail"] else [],
                        "layer": "/".join(p["plane_pair"]), "value": p["z_max_mohm"], "target": p["z_target_mohm"],
                        "message": f"{p['rail']}: PDN empedansı {a:g}-{b:g} MHz bandında hedefi "
                                   f"({p['z_target_mohm']:g} mΩ) aşıyor, en yüksek {p['z_max_mohm']:g} mΩ"})
            except (KeyError, ValueError) as e:
                extra["pdn"] = {"error": f"PDN tanımı okunamadı: {e}"}
            timings["pdn"] = time.perf_counter() - t
        else:
            extra["pdn"] = {"error": "PDN tanımı yok: kartın yanına pdn.json koyun ya da --pdn verin"}
    if "emc" in keys:
        t = time.perf_counter()
        f = emc_precheck(board, rules, res)
        extra["emc"] = f
        res["violations"].extend(f)
        timings["emc"] = time.perf_counter() - t
    if "circuit" in keys:
        from . import circuit
        t = time.perf_counter()
        ps = None
        if pdn:
            try:
                ps = pdn_spec(board, pdn)
            except (KeyError, ValueError):
                ps = None
        br = bitrate or (getattr(rules, "bitrate_gbps", None) or 3.2) * 1e9
        try:
            extra["circuit"] = circuit.run(board, rules, res_ordered, vias, out_dir=out, pdn_spec=ps, bitrate=br,
                                           engine=engine, log=log)
        except ValueError as e:
            extra["circuit"] = {"engine": "-", "note": str(e), "nets": [], "crosstalk": [], "errors": []}
        timings["circuit"] = time.perf_counter() - t
    heavy = [k for k in keys if k in HEAVY]
    if heavy:
        t = time.perf_counter()
        extra.update(run_heavy(board, rules, out, heavy, pdn=pdn, openems_python=openems_python, log=log))
        timings["heavy"] = time.perf_counter() - t
    res["analyses"] = {"enabled": keys, "engine": engine or "auto", "seconds": {k: round(v, 3) for k, v in timings.items()}}
    res["extra"] = extra
    res["summary"]["violations"] = len(res["violations"])
    res["summary"]["seconds"] = round(time.perf_counter() - t0, 2)
    _write(res, out)
    return res


def _write(res: dict, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    p = out / "results.json"
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
    from .report import write_html
    write_html(res, out / "report.html")
