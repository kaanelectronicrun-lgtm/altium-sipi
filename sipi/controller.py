"""Analiz kontrolcusu: is listesi, onbellek (cache), zamanlayici, artimli analiz.

Akis:
  Board + Rules
    -> hedef netler
    -> kesit isleri (katman, genislik, [aralik]) -> tekillestir -> cache'te olmayanlari coz
    -> net bazinda kanal (scikit-rf) -> Touchstone + TDR
    -> diff pair ve crosstalk kontrolleri
    -> DRC ihlalleri + results.json + report.html

Artimli analiz iki seviyede:
  1. Kesit sonuclari icerik ozetine (sha256) gore .sipi_cache/ altinda saklanir.
     Ayni stackup/genislik tekrar cozulmez.
  2. Her netin imzasi (izleri + stackup + kurallar) onceki results.json ile
     karsilastirilir; degismeyen netlerin Touchstone dosyalari yeniden yazilmaz.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import math
import os
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from . import geometry
from .model import Board, Rules
from .solvers import analytic, channel, fd2d

C0 = 299792458.0


# --------------------------------------------------------------------------- kesit isi
# fd2d varsayilan agi microstrip'te Z0'i ~%2-3 dusuk veriyor (ag inceltildikce yukari yakinsiyor).
# 8 kat incelikte js_2d_fields ve kisi ile fark %0.5 civarinda, kesit basina ~0.1 s.
# Degistirirseniz xs_job'daki "v" surumunu artirin ki onbellek yenilensin.
FD2D_REFINE = 8.0


def xs_job(board: Board, layer: str, width: float, spacing: float | None, solver: str) -> dict:
    ctx = board.stackup.cross_section(layer)
    job = {"v": 3, "solver": solver, "kind": ctx.kind, "w": round(width, 6), "t": round(ctx.t, 6),
           "h1": round(ctx.h1, 6), "er1": ctx.er1, "h2": round(ctx.h2, 6), "er2": ctx.er2,
           "s": None if spacing is None else round(spacing, 6),
           "sm_t": round(ctx.sm_t, 6) if ctx.kind == "microstrip" else 0.0, "sm_er": ctx.sm_er}
    return job


def job_key(job: dict) -> str:
    return hashlib.sha256(json.dumps(job, sort_keys=True).encode()).hexdigest()[:24]


def run_xs(job: dict) -> dict:
    """Tek bir kesiti cozer. Surec havuzunda calisabilmesi icin modul seviyesinde."""
    t0 = time.perf_counter()
    k, w, t, s = job["kind"], job["w"], job["t"], job["s"]
    if job["solver"] == "fd2d":
        if k == "microstrip":
            xs = fd2d.microstrip_section(w, job["h1"], t, job["er1"], s=s,
                                         sm_t=job.get("sm_t", 0.0), sm_er=job.get("sm_er", 3.5))
        else:
            xs = fd2d.stripline_section(w, job["h1"], job["h2"], t, job["er1"], job["er2"], s=s)
        r = fd2d.solve(xs, refine=FD2D_REFINE)
        out = {"z0": r.z0, "eps_eff": r.eps_eff, "nodes": r.nodes}
        if s is not None:
            out.update(z_odd=r.z_odd, z_even=r.z_even, z_diff=r.z_diff,
                       eps_odd=r.eps_odd, eps_even=r.eps_even,
                       next_coeff=r.next_coeff, fext_factor=r.fext_factor)
    elif job["solver"] == "fastercap":
        # FasterCap (harici, FastFieldSolvers): lehim maskesi bu modelde yok
        from .solvers import fastercap
        out = fastercap.solve_job(job)
    else:
        if k == "microstrip":
            z0, ee = analytic.microstrip(w, job["h1"], t, job["er1"])
            h_ref = job["h1"]
        else:
            er = (job["er1"] * job["h1"] + job["er2"] * job["h2"]) / (job["h1"] + job["h2"])
            z0, ee = analytic.stripline(w, job["h1"], job["h2"], t, er)
            h_ref = min(job["h1"], job["h2"])
        out = {"z0": z0, "eps_eff": ee}
        if s is not None:
            if k == "microstrip":
                zd, ze = analytic.edge_coupled_zdiff_ipc(z0, s, h_ref, k), None   # IPC-2141, kaba tahmin
            else:
                zd, ze = analytic.stripline_coupled_zdiff(w, s, job["h1"], job["h2"], t, er)
            out.update(z_diff=zd, z_odd=zd / 2, z_even=ze, next_coeff=None, fext_factor=None)
    out["seconds"] = round(time.perf_counter() - t0, 3)
    return out


class Cache:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def get(self, key: str) -> dict | None:
        p = self.root / f"{key}.json"
        if p.exists():
            try:
                return json.loads(p.read_text())
            except json.JSONDecodeError:
                return None
        return None

    def put(self, key: str, value: dict) -> None:
        tmp = self.root / f"{key}.tmp"
        tmp.write_text(json.dumps(value))
        os.replace(tmp, self.root / f"{key}.json")


@dataclass
class Scheduler:
    cache: Cache
    jobs: int = 0                    # 0 -> cpu sayisi
    hits: int = 0
    solved: int = 0
    _pending: dict[str, dict] = field(default_factory=dict)
    results: dict[str, dict] = field(default_factory=dict)

    def submit(self, job: dict) -> str:
        key = job_key(job)
        if key in self.results or key in self._pending:
            return key
        cached = self.cache.get(key)
        if cached is not None:
            self.results[key] = cached
            self.hits += 1
        else:
            self._pending[key] = job
        return key

    def run(self) -> None:
        if not self._pending:
            return
        keys = list(self._pending)
        workers = self.jobs or (os.cpu_count() or 1)
        if workers > 1 and len(keys) > 1:
            with ProcessPoolExecutor(max_workers=min(workers, len(keys))) as ex:
                outs = list(ex.map(run_xs, [self._pending[k] for k in keys]))
        else:
            outs = [run_xs(self._pending[k]) for k in keys]
        for k, o in zip(keys, outs):
            self.results[k] = o
            self.cache.put(k, o)
            self.solved += 1
        self._pending.clear()


# --------------------------------------------------------------------------- analiz
def _match_any(name: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(name, p) for p in patterns)


def _diff_pairs(board: Board, rules: Rules) -> list[tuple[str, str, Any]]:
    names = set(board.net_names())
    pairs = []
    for rule in rules.diff_pairs:
        for n in sorted(names):
            if fnmatch.fnmatchcase(n, rule.pos_pattern) and n.endswith(rule.neg_suffix_from):
                neg = n[: -len(rule.neg_suffix_from)] + rule.neg_suffix_to
                if neg in names:
                    pairs.append((n, neg, rule))
    return pairs


def _net_signature(board: Board, net: str, rules: Rules, solver: str) -> str:
    payload = {
        "tracks": sorted([t.model_dump() for t in board.tracks_of(net)], key=lambda d: json.dumps(d, sort_keys=True)),
        "arcs": [a.model_dump() for a in board.arcs if a.net == net],
        # via ekleme, silme ve tasima da neti degistirir (via sayisi, goz ve via analizi buna bagli)
        "vias": sorted([v.model_dump() for v in board.vias if v.net == net], key=lambda d: json.dumps(d, sort_keys=True)),
        "stackup": board.stackup.model_dump(),
        "rules": rules.model_dump(), "solver": solver,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:24]


def _safe(name: str) -> str:
    """Dosya adi icin guvenli ve benzersiz ad.

    Nokta kullanilmaz (scikit-rf "+3.3V" icindeki ".3V"yi uzanti sanip .s2p eklemiyordu) ve
    karakter degistiyse ad kisa bir ozetle tekillestirilir ("/D+" ile "/D-" ayni dosyaya yazilmasin).
    """
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name) or "net"
    if safe != name:
        safe += "_" + hashlib.sha1(name.encode("utf-8")).hexdigest()[:6]
    return safe


def analyze(board: Board, rules: Rules, out_dir: str | Path, solver: str = "fd2d",
            all_nets: bool = False, jobs: int = 0, cache_dir: str | Path | None = None,
            log=print) -> dict:
    t_start = time.perf_counter()
    out = Path(out_dir)
    (out / "touchstone").mkdir(parents=True, exist_ok=True)
    cache = Cache(Path(cache_dir) if cache_dir else out / ".sipi_cache")
    sched = Scheduler(cache=cache, jobs=jobs)

    prev: dict[str, dict] = {}
    prev_path = out / "results.json"
    if prev_path.exists():
        try:
            prev = {n["net"]: n for n in json.loads(prev_path.read_text(encoding="utf-8"))["nets"]}
        except (json.JSONDecodeError, KeyError):
            prev = {}

    plane_ids = {c.id for c in board.stackup.copper if c.kind == "plane"}
    pairs = _diff_pairs(board, rules)
    xt_patterns = [p for r in rules.crosstalk for p in r.net_patterns]
    all_names = [n for n in board.net_names() if board.tracks_of(n)]
    if all_nets or not (rules.impedance or rules.diff_pairs or rules.crosstalk):
        targets = all_names
    else:
        targets = [n for n in all_names
                   if any(r.matches(n) for r in rules.impedance)
                   or any(n in (p, q) for p, q, _ in pairs)
                   or _match_any(n, xt_patterns)]

    # 1) kesit islerini topla
    net_groups: dict[str, list] = {}
    for net in targets:
        groups = [g for g in geometry.group_segments(board, net) if g.layer not in plane_ids]
        net_groups[net] = []
        for g in groups:
            key = sched.submit(xs_job(board, g.layer, g.width, None, solver))
            net_groups[net].append((g, key))

    pair_jobs = []
    for p, q, rule in pairs:
        runs = geometry.parallel_runs(board.tracks_of(p), board.tracks_of(q), max_spacing=2.0)
        dom = geometry.dominant_run(runs)
        key = sched.submit(xs_job(board, dom.layer, dom.width, dom.spacing, solver)) if dom else None
        skey = sched.submit(xs_job(board, dom.layer, dom.width, None, solver)) if dom else None
        pair_jobs.append((p, q, rule, dom, key, skey))

    xt_jobs = []
    pair_set = {frozenset((p, q)) for p, q, _ in _diff_pairs(board, rules)}
    for rule in rules.crosstalk:
        nets = [n for n in all_names if _match_any(n, rule.net_patterns)]
        for i, a in enumerate(nets):
            for b in nets[i + 1:]:
                if frozenset((a, b)) in pair_set:
                    continue   # bir diff pair'in iki bacagi bilerek kuplajlidir; crosstalk sayilmaz
                runs = geometry.parallel_runs(board.tracks_of(a), board.tracks_of(b),
                                              max_spacing=rule.max_check_spacing_mm)
                worst = geometry.worst_coupling_run(runs)
                if worst is None or worst.length < rule.min_parallel_mm:
                    continue
                key = sched.submit(xs_job(board, worst.layer, worst.width, worst.spacing, solver))
                xt_jobs.append((a, b, rule, worst, key))

    n_jobs = len(sched._pending)
    log(f"Kesit isleri: {n_jobs} cozulecek, {sched.hits} onbellekten")
    sched.run()
    R = sched.results

    # 2) net bazinda kanal
    freq = channel.frequency(rules.f_max_ghz, rules.f_points)
    violations: list[dict] = []
    net_results = []
    changed = []
    for net in targets:
        sig = _net_signature(board, net, rules, solver)
        segs = []
        line_segs = []
        rule = next((r for r in rules.impedance if r.matches(net)), None)
        for g, key in net_groups[net]:
            r = R[key]
            ctx = board.stackup.cross_section(g.layer)
            er_fill = ctx.er1 if ctx.kind == "microstrip" else (ctx.er1 * ctx.h1 + ctx.er2 * ctx.h2) / (ctx.h1 + ctx.h2)
            seg = {"layer": g.layer, "kind": ctx.kind, "width_mm": round(g.width, 4),
                   "length_mm": round(g.length, 3), "z0": round(r["z0"], 2), "eps_eff": round(r["eps_eff"], 3)}
            if rule:
                dev = (r["z0"] - rule.z0) / rule.z0 * 100.0
                seg["deviation_pct"] = round(dev, 1)
                if abs(dev) > rule.tolerance_pct:
                    violations.append({"type": "impedance", "net": net, "nets": [net], "layer": g.layer,
                                       "value": round(r["z0"], 1), "target": rule.z0,
                                       "message": f"{net} / {g.layer} / {g.width:.3f} mm: Z0={r['z0']:.1f} ohm, "
                                                  f"hedef {rule.z0:.0f} ohm +/-{rule.tolerance_pct:.0f}%"})
            segs.append(seg)
            line_segs.append(channel.LineSegment(z0=r["z0"], eps_eff=r["eps_eff"], er=er_fill,
                                                 tan_d=ctx.tan_d, width_mm=g.width, length_mm=g.length,
                                                 sigma=rules.copper_conductivity))
        if not line_segs:
            continue
        ts_name = f"{_safe(net)}.s2p"
        ts_path = out / "touchstone" / ts_name
        reuse = prev.get(net, {}).get("signature") == sig and ts_path.exists() and "tdr" in prev.get(net, {})
        if reuse:
            nr = dict(prev[net])
            nr["segments"] = segs
        else:
            changed.append(net)
            ntw = channel.cascade(line_segs, freq, name=_safe(net))
            ntw.write_touchstone(filename=ts_name[:-4], dir=str(out / "touchstone"))
            delay_ns = sum(s.length_mm * 1e-3 * math.sqrt(s.eps_eff) / C0 for s in line_segs) * 1e9
            t_ns, z = channel.tdr_impedance(ntw)
            keep = t_ns <= 2.0 * delay_ns + 0.3
            t_ns, z = t_ns[keep], z[keep]
            step = max(1, len(t_ns) // 300)
            nr = {
                "net": net, "signature": sig,
                "length_mm": round(sum(s.length_mm for s in line_segs), 3),
                "delay_ps": round(delay_ns * 1000, 1),
                "vias": geometry.via_count(board, net),
                "il_db": round(channel.insertion_loss_db(ntw, rules.report_freq_ghz), 3),
                "il_freq_ghz": rules.report_freq_ghz,
                "touchstone": f"touchstone/{ts_name}",
                "tdr": {"t_ns": np.round(t_ns[::step], 4).tolist(), "z": np.round(z[::step], 2).tolist()},
            }
        nr["segments"] = segs
        nr["z_min"] = min(s["z0"] for s in segs)
        nr["z_max"] = max(s["z0"] for s in segs)
        nr["target_z0"] = rule.z0 if rule else None
        net_results.append(nr)

    # 3) diff pair
    pair_results = []
    for p, q, rule, dom, key, skey in pair_jobs:
        lp, lq = geometry.total_length(board, p), geometry.total_length(board, q)
        item = {"pos": p, "neg": q, "target_zdiff": rule.zdiff,
                "skew_mm": round(abs(lp - lq), 3)}
        if dom is None:
            item["message"] = "Paralel kosu bulunamadi (ciftin izleri ayni katmanda yan yana degil)"
            violations.append({"type": "diff_pair", "net": f"{p}/{q}", "nets": [p, q], "message": item["message"]})
        else:
            r = R[key]
            zd = r["z_diff"]
            dev = (zd - rule.zdiff) / rule.zdiff * 100.0
            item.update(layer=dom.layer, width_mm=round(dom.width, 4), spacing_mm=round(dom.spacing, 4),
                        coupled_mm=round(dom.length, 2), z_diff=round(zd, 2), deviation_pct=round(dev, 1),
                        z_odd=round(r["z_odd"], 2) if r.get("z_odd") else None)
            # Diferansiyel gecikme: kuplajli bolumde tek (odd) mod eps_eff'i, kalan boyda tek hat.
            # (Tek hattin eps_eff'i microstrip ciftte gecikmeyi ~%7 uzun gosterir.)
            ee_odd = r.get("eps_odd")
            if ee_odd:
                ee_single = R[skey]["eps_eff"]
                coupled = min(dom.length, (lp + lq) / 2)
                rest = max(0.0, (lp + lq) / 2 - coupled)
                d_ps = (coupled * math.sqrt(ee_odd) + rest * math.sqrt(ee_single)) * 1e-3 / C0 * 1e12
                item.update(eps_odd=round(ee_odd, 3), eps_even=round(r["eps_even"], 3), delay_ps=round(d_ps, 1))
            if abs(dev) > rule.tolerance_pct:
                violations.append({"type": "diff_pair", "net": f"{p}/{q}", "nets": [p, q], "layer": dom.layer,
                                   "value": round(zd, 1),
                                   "target": rule.zdiff,
                                   "message": f"{p}/{q}: Zdiff={zd:.1f} ohm, hedef {rule.zdiff:.0f} ohm "
                                              f"+/-{rule.tolerance_pct:.0f}% (w={dom.width:.3f}, s={dom.spacing:.3f} mm)"})
        pair_results.append(item)

    # Ciftin bacaklarinin net satirlarinda da diferansiyel (tek mod) gecikmeyi goster
    by_net = {n["net"]: n for n in net_results}
    for item in pair_results:
        if "delay_ps" in item:
            for leg in (item["pos"], item["neg"]):
                if leg in by_net:
                    by_net[leg]["delay_ps"] = item["delay_ps"]
                    by_net[leg]["delay_mode"] = "diferansiyel (tek mod)"

    # 4) crosstalk
    xt_results = []
    for a, b, rule, worst, key in xt_jobs:
        r = R[key]
        item = {"net_a": a, "net_b": b, "layer": worst.layer, "spacing_mm": round(worst.spacing, 4),
                "parallel_mm": round(worst.length, 2)}
        kb = r.get("next_coeff")
        if kb is None:
            item["message"] = "Analitik cozucu crosstalk hesaplamaz; --solver fd2d kullanin"
        else:
            ee = r["eps_eff"]
            v = C0 / math.sqrt(ee)
            tr = rules.rise_time_ps * 1e-12
            l_sat = tr * v / 2.0
            next_pct = 100.0 * kb * min(1.0, worst.length * 1e-3 / l_sat)
            fext_pct = 100.0 * abs(r["fext_factor"]) * (worst.length * 1e-3 / v) / tr
            item.update(next_coeff=round(kb, 4), next_pct=round(next_pct, 2), fext_pct=round(fext_pct, 2),
                        saturation_mm=round(l_sat * 1e3, 1))
            if next_pct > rule.max_next_pct:
                violations.append({"type": "crosstalk", "net": f"{a}/{b}", "nets": [a, b], "layer": worst.layer,
                                   "value": round(next_pct, 2),
                                   "target": rule.max_next_pct,
                                   "message": f"{a} <-> {b} ({worst.layer}): NEXT %{next_pct:.1f} "
                                              f"> %{rule.max_next_pct:.1f}, aralik {worst.spacing:.3f} mm, "
                                              f"paralel {worst.length:.1f} mm"})
        xt_results.append(item)

    results = {
        "format": "altium-sipi-results/1",
        "source": board.source,
        "solver": solver,
        "summary": {
            "nets": len(net_results), "changed_nets": len(changed), "changed": changed, "diff_pairs": len(pair_results),
            "crosstalk_pairs": len(xt_results), "violations": len(violations),
            "xs_solved": sched.solved, "xs_cache_hits": sched.hits,
            "seconds": round(time.perf_counter() - t_start, 2),
        },
        "violations": violations,
        "nets": net_results,
        "diff_pairs": pair_results,
        "crosstalk": xt_results,
    }
    # Atomik yazim: canli panel yarim dosya okumasin
    tmp = prev_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, prev_path)
    from .report import write_html
    write_html(results, out / "report.html")
    return results
