"""2D cozucuyu (fd2d) openEMS 3D tam dalga simulasyonuyla dogrulama.

  sipi openems-dogrula Kart.sipi.json --rules rules.json --python <openEMS python'u>

Karttaki kurallara giren yapilari toplar:
  - empedans hedefi olan netlerin her (katman, genislik) kesiti   -> Z0, eps_eff
  - diferansiyel ciftler (katman, w, s)                           -> Zdiff, Zodd, Zeven
  - crosstalk kontrolundeki komsu iz ciftleri                      -> NEXT Kb, FEXT faktoru
Her yapi icin fd2d, analitik formul ve openEMS ile hesaplar, farklari yuzde olarak
bir Markdown tablosuna (dogrulama.md) ve JSON'a yazar.

openEMS betikleri ayri bir surecte, verilen Python ile calistirilir; bu sayede
openEMS'in kendi sanal ortami (.venv-ems) sipi'ninkinden ayri kalabilir.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from .controller import analyze, run_xs, xs_job
from .model import Board, Rules
from .solvers import fd2d
from .solvers.openems_adapter import coupled_from_modes, line_params, write_line_script

MU0EPS0 = fd2d.MU0 * fd2d.EPS0
REFINED = {"fine_um": 5.0, "dx_um": 50.0, "cells_per_dielectric": 20, "coarse_um": 100.0}


def _dominant_width(board: Board, net: str, layer: str) -> float | None:
    c = Counter()
    for t in board.tracks_of(net):
        if t.layer == layer:
            c[round(t.width, 4)] += t.length
    return c.most_common(1)[0][0] if c else None


def collect_structures(board: Board, results: dict) -> list[dict]:
    out, seen = [], set()

    def add(what, name, layer, w, s=None, extra=None):
        key = (what if what != "zdiff" else "pair", layer, round(w, 4), None if s is None else round(s, 4))
        if key in seen:
            return
        seen.add(key)
        out.append({"what": what, "name": name, "layer": layer, "w": w, "s": s, **(extra or {})})

    for n in results.get("nets", []):
        if n.get("target_z0") is None:
            continue
        for seg in n["segments"]:
            add("z0", f"{n['net']} ({seg['layer']}, w={seg['width_mm']:.3f})", seg["layer"], seg["width_mm"])
    for p in results.get("diff_pairs", []):
        add("zdiff", f"{p['pos']}/{p['neg']} ({p['layer']}, w={p['width_mm']:.3f}, s={p['spacing_mm']:.3f})",
            p["layer"], p["width_mm"], p["spacing_mm"])
    for x in results.get("crosstalk", []):
        w = _dominant_width(board, x["net_a"], x["layer"])
        if w is None:
            continue
        add("xtalk", f"{x['net_a']}/{x['net_b']} ({x['layer']}, w={w:.3f}, s={x['spacing_mm']:.3f})",
            x["layer"], w, x["spacing_mm"], {"parallel_mm": x["parallel_mm"]})
    return out


def _fd2d_modes(job: dict) -> dict:
    """fd2d sonucu, analizde kullanilanla ayni ayarlarla (ag inceltme, lehim maskesi)."""
    r = run_xs({**job, "solver": "fd2d"})
    if job["s"] is None:
        return {"z0": r["z0"], "eps_eff": r["eps_eff"]}
    return {k: r[k] for k in ("z_diff", "z_odd", "z_even", "eps_odd", "eps_even", "next_coeff", "fext_factor")}


def _run_ems(python: str, script: Path, log) -> dict:
    t0 = time.time()
    script = Path(script).resolve()      # cwd betik klasoru; goreli yol orada bulunamaz
    p = subprocess.run([python, str(script)], cwd=script.parent, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"openEMS betigi basarisiz: {script.name}\n{p.stderr[-2000:]}")
    res = json.loads(p.stdout.strip().splitlines()[-1])
    log(f"  {script.stem}: Z={res['z']:.2f} ohm, eps_eff={res['eps_eff']:.3f} "
        f"({res['cells']} hucre, {time.time() - t0:.0f} s)")
    return res


def _ems_struct(board, st, job, work, python, refine, log, threads) -> dict:
    over = REFINED if refine else {}
    sfx = "_ince" if refine else ""
    kw = dict(kind=job["kind"], w=job["w"], t=job["t"], h1=job["h1"], er1=job["er1"],
              h2=job["h2"], er2=job["er2"], sm_t=job.get("sm_t", 0.0), sm_er=job.get("sm_er", 3.5),
              threads=threads, **over)
    base = f"{st['what']}_{len(list(work.glob('*.py')))}{sfx}"
    if job["s"] is None:
        sc = write_line_script(work / f"{base}.py", line_params(tag=base, **kw), desc=st["name"])
        r = _run_ems(python, sc, log)
        return {"z0": r["z"], "eps_eff": r["eps_eff"], "cells": r["cells"], "seconds": r["seconds"]}
    modes = {}
    for m in ("even", "odd"):
        tag = f"{base}_{m}"
        sc = write_line_script(work / f"{tag}.py", line_params(s=job["s"], mode=m, tag=tag, **kw),
                               desc=f"{st['name']} {m} mod")
        modes[m] = _run_ems(python, sc, log)
    out = coupled_from_modes(modes["even"]["z"], modes["even"]["eps_eff"],
                             modes["odd"]["z"], modes["odd"]["eps_eff"])
    out.update(eps_even=modes["even"]["eps_eff"], eps_odd=modes["odd"]["eps_eff"],
               cells=modes["odd"]["cells"], seconds=modes["even"]["seconds"] + modes["odd"]["seconds"])
    return out


def _pct(a, ref):
    if a is None or ref is None or ref == 0:
        return None
    return 100.0 * (a - ref) / ref


def validate(board: Board, rules: Rules, out_dir: Path, python: str, refine: bool = False,
             threads: int = 0, log=print) -> dict:
    out_dir = Path(out_dir)
    work = out_dir / "openems"
    work.mkdir(parents=True, exist_ok=True)
    res = analyze(board, rules, out_dir / "analiz", solver="fd2d", log=lambda *a: None)
    rows = []
    for st in collect_structures(board, res):
        log(st["name"])
        job = xs_job(board, st["layer"], st["w"], st["s"], "fd2d")
        an = run_xs({**job, "solver": "analytic"})
        row = {**st, "kind": job["kind"],
               "geometry": {k: job[k] for k in ("t", "h1", "er1", "h2", "er2", "sm_t", "sm_er")},
               "fd2d": _fd2d_modes(job), "analytic": {k: an.get(k) for k in ("z0", "eps_eff", "z_diff", "z_even")},
               "openems": _ems_struct(board, st, job, work, python, False, log, threads)}
        if refine:
            row["openems_ince"] = _ems_struct(board, st, job, work, python, True, log, threads)
        rows.append(row)
    summary = {"rows": rows, "rise_time_ps": rules.rise_time_ps,
               "settings": {"normal": {k: v for k, v in line_params("microstrip", 0.1, 0.035, 0.1, 4).items()
                                       if k in ("fine_um", "coarse_um", "dx_um", "cells_per_dielectric",
                                                "len_um", "f_max", "f_eval", "end_criteria")},
                            "ince": REFINED if refine else None}}
    (out_dir / "dogrulama.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    (out_dir / "dogrulama.md").write_text(to_markdown(summary), encoding="utf-8")
    return summary


def to_markdown(summary: dict) -> str:
    rows = summary["rows"]
    tr = summary["rise_time_ps"] * 1e-12
    refine = any("openems_ince" in r for r in rows)
    ref_name = "openEMS ince" if refine else "openEMS"
    L = ["# fd2d / analitik / openEMS karsilastirmasi", "",
         f"Referans: {ref_name}. Yuzde farklar (cozucu - referans) / referans.", ""]

    def line(name, q, fd, an, fast, ref, fmt="{:.2f}"):
        f = lambda v: "-" if v is None else fmt.format(v)
        p = lambda v: "-" if v is None else f"{v:+.1f}%"
        cells = [name, q, f(fd), p(_pct(fd, ref)), f(an), p(_pct(an, ref))]
        if refine:
            cells += [f(fast), p(_pct(fast, ref))]
        cells += [f(ref)]
        return "| " + " | ".join(cells) + " |"

    head = ["Yapi", "Buyukluk", "fd2d", "fark", "Analitik", "fark"]
    if refine:
        head += ["openEMS hizli", "fark"]
    head += [ref_name]
    L += ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in rows:
        fd, an = r["fd2d"], r["analytic"]
        fast = r["openems"] if refine else None
        ref = r.get("openems_ince") or r["openems"]
        g = lambda d, k: None if d is None else d.get(k)
        nm = r["name"]
        ms = r["kind"] == "microstrip"
        if r["what"] == "z0":
            L.append(line(nm, "Z0 (ohm)", fd["z0"], an["z0"], g(fast, "z0"), ref["z0"]))
            L.append(line("", "eps_eff", fd["eps_eff"], an["eps_eff"], g(fast, "eps_eff"), ref["eps_eff"], "{:.3f}"))
        else:
            L.append(line(nm, "Zdiff (ohm)", fd["z_diff"], an.get("z_diff"), g(fast, "z_diff"), ref["z_diff"]))
            L.append(line("", "Zeven (ohm)", fd["z_even"], an.get("z_even"), g(fast, "z_even"), ref["z_even"]))
            L.append(line("", "eps_eff tek/odd", fd["eps_odd"], None, g(fast, "eps_odd"), ref["eps_odd"], "{:.3f}"))
            L.append(line("", "eps_eff cift/even", fd["eps_even"], None, g(fast, "eps_even"), ref["eps_even"], "{:.3f}"))
            if r["what"] == "xtalk":
                L.append(line("", "NEXT Kb (%)", 100 * fd["next_coeff"], None,
                              None if fast is None else 100 * fast["next_coeff"], 100 * ref["next_coeff"]))
                plen = r["parallel_mm"] * 1e-3
                fx = lambda d: None if d is None else 100 * abs(d["fext_factor"]) * plen \
                    * ((d["eps_odd"] + d["eps_even"]) / 2) ** 0.5 / 299792458.0 / tr
                L.append(line("", f"FEXT % ({r['parallel_mm']:.0f} mm)", fx(fd), None, fx(fast), fx(ref)))
    s = summary["settings"]["normal"]
    sm = next((r["geometry"] for r in rows if r["kind"] == "microstrip"), None)
    L += ["", "## Notlar", ""]
    if sm and sm.get("sm_t"):
        L.append(f"- Dis katman hatlarinda {sm['sm_t'] * 1000:.0f} um lehim maskesi (er {sm['sm_er']:.1f}) "
                 "fd2d ve openEMS'te var. Analitik microstrip formulu maskeyi icermez; maske Z0'i yaklasik %3 dusurur.")
    L.append("- Analitik Zdiff: microstrip ciftte IPC-2141 yaklasimi, gomulu (stripline) ciftte Cohn'un cozumu "
             "+ kalinlik duzeltmesi. Ikisi de yalniz tahmin; karar icin fd2d kullanilir.")
    L += ["", "## openEMS ayarlari", "",
          "- Model: duz hat, kalin PEC iz, kayipsiz; iki ucta PML_8. Besleme iz ile GND arasinda E kaynagi "
          "(stripline'da iz ile iki duzlem arasinda simetrik).",
          "- Z ve eps_eff iki olcum duzleminde (4.2 mm arali) gerilim ve akimdan; hat sonu yansimalarindan etkilenmez.",
          f"- Gauss darbesi 0-{s['f_max'] / 1e9:.0f} GHz; Z ve eps_eff {s['f_eval'][0] / 1e9:.0f}-"
          f"{s['f_eval'][1] / 1e9:.0f} GHz bandinin medyani (quasi-TEM, fd2d statik).",
          f"- Hizli mesh: iz cevresi en ince {s['fine_um']:.0f} um, uzakta en kaba {s['coarse_um']:.0f} um, "
          f"yayilma yonu {s['dx_um']:.0f} um, her dielektrik {s['cells_per_dielectric']} hucre, "
          f"hat boyu {s['len_um'] / 1000:.0f} mm, bitis olcutu {s['end_criteria']:g} (-40 dB)."]
    if refine:
        i = summary["settings"]["ince"]
        L.append(f"- Ince mesh: en ince {i['fine_um']:.0f} um, yayilma {i['dx_um']:.0f} um, "
                 f"dielektrik basina {i['cells_per_dielectric']} hucre, en kaba {i['coarse_um']:.0f} um.")
    L += ["- Cift hatlar cift (even) ve tek (odd) modda ayri simule edildi; NEXT/FEXT bu iki moddan "
          "L ve C matrisleri cikarilarak hesaplandi (fd2d ile ayni tanim).",
          "- FEXT %: |FEXT faktoru| x paralel boy / v / yukselme suresi "
          f"({summary['rise_time_ps']:.0f} ps), sipi'nin crosstalk kontroluyle ayni formul."]
    tot = sum((r["openems"].get("seconds") or 0) + ((r.get("openems_ince") or {}).get("seconds") or 0) for r in rows)
    L.append(f"- Toplam openEMS suresi: {tot / 60:.1f} dk.")
    return "\n".join(L) + "\n"


def main_cli(a) -> int:
    from .loader import load_altium_json, load_rules
    rules = load_rules(a.rules)
    board = load_altium_json(a.board, rules)
    out = Path(a.out or (Path(a.board).name.replace(".sipi.json", "") + "_openems"))
    s = validate(board, rules, out, python=a.python or sys.executable, refine=a.refine, threads=a.threads)
    print((out / "dogrulama.md").read_text(encoding="utf-8"))
    print(f"Yazildi: {out / 'dogrulama.md'}")
    return 0 if s["rows"] else 1
