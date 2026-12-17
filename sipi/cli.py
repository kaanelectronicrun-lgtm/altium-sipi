"""Komut satiri.

  sipi analyze  Kart.sipi.json --rules rules.json --out sonuc/ [--analyses si,via,eye,pdn,emc] [--pdn pdn.json]
  sipi analyses                                          (analiz tiplerini listele)
  sipi watch    C:/Projeler/Kart --rules rules.json      (canli mod: Altium ciktisini izler, hafif analizler)
  sipi xs       --kind microstrip --w 0.15 --h 0.1 --t 0.035 --er 4.2 [--s 0.15]
  sipi openems  --w 0.3 --h 0.2 --er 4.3 --len 20 --out msl_sim.py
  sipi overlay  [C:/Projeler/Kartim]                     (Altium ustunde saydam panel)
  sipi serve    --port 8765                              (FastAPI, istege bagli)
  sipi emcheck  Kart.sipi.json --rules rules.json [--pdn pdn.json]   (FasterCap/FastHenry/ngspice/openEMS capraz kontrol)
  sipi emtools                                           (harici EM araclarini bul ve surumlerini yaz)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .controller import analyze, run_xs
from .loader import load_altium_json, load_rules


def _print_summary(res: dict) -> None:
    s = res["summary"]
    print(f"{s['nets']} net, {s['diff_pairs']} cift, {s['crosstalk_pairs']} crosstalk cifti, "
          f"{s['violations']} ihlal ({s['seconds']} s; {s.get('xs_solved', 0)} kesit cozuldu, "
          f"{s.get('xs_cache_hits', 0)} onbellekten, {s['changed_nets']} net degisti)")
    for v in res["violations"]:
        print(f"  [{v['type']}] {v['message']}")


def cmd_analyze(a) -> int:
    if str(a.board).lower().endswith(".kicad_pcb"):
        try:   # KiCad karti: kicad-sipi paketi (yukleyici + net sinifi hedefleri) kuruluysa ona devret
            from kicad_sipi.cli import main as kicad_main
        except ModuleNotFoundError as e:
            if not (e.name or "").startswith("kicad_sipi"):
                raise   # kicad_sipi kurulu ama icindeki bir bagimlilik eksik: gercek hatayi goster
            print("KiCad karti (.kicad_pcb) icin kicad-sipi paketi kurulu degil.\n"
                  "Kurmak icin: pip install -e <kicad-sipi klasoru>  (ya da KUR_KICAD.bat)", file=sys.stderr)
            return 2
        argv = ["analyze", a.board, "--solver", a.solver, "--jobs", str(a.jobs)]
        argv += ["--rules", a.rules] if a.rules else []
        argv += ["--out", a.out] if a.out else []
        argv += ["--all-nets"] if a.all_nets else []
        argv += ["--fail-on-violation"] if a.fail_on_violation else []
        return kicad_main(argv)
    from . import analyses as A
    try:
        keys = A.parse(a.analyses)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    rules = load_rules(a.rules)
    board = load_altium_json(a.board, rules)
    out = Path(a.out or Path(a.board).with_suffix("").with_suffix("").name + "_sipi")
    pdn = A.find_pdn(Path(a.board), a.pdn) if ("pdn" in keys or "circuit" in keys) else None
    if a.engine == "ngspice":
        from .circuit import ngspice_status
        if not ngspice_status():
            print("ngspice bulunamadi; devre analizi numpy ile yapilacak.", file=sys.stderr)
    res = A.run(board, rules, out, keys=keys, pdn=pdn, solver=a.solver, all_nets=a.all_nets, jobs=a.jobs,
                bitrate=a.bitrate * 1e9 if a.bitrate else None, openems_python=a.openems_python,
                engine=a.engine)
    _print_summary(res)
    c = res.get("extra", {}).get("circuit")
    if c:
        print(f"Devre analizi motoru: {c.get('engine')}" + (f" ({c['note']})" if c.get("note") else ""))
    for k, v in res.get("extra", {}).items():
        if isinstance(v, dict) and v.get("error"):
            print(f"  [{k}] {v['error']}")
    print("Analizler: " + ", ".join(f"{k} {t:g} s" for k, t in res["analyses"]["seconds"].items()))
    print(f"Rapor: {out / 'report.html'}")
    return 1 if (a.fail_on_violation and res["violations"]) else 0


def cmd_watch(a) -> int:
    from .watcher import watch
    watch(Path(a.folder), a.rules, a.solver, a.jobs, analyses=a.analyses, engine=a.engine)
    return 0


def cmd_analyses(a) -> int:
    from .analyses import ANALYSES
    print(f"{'anahtar':10s} {'agirlik':8s} {'varsayilan':10s} {'canli':6s} aciklama")
    for k, x in ANALYSES.items():
        print(f"{k:10s} {x.weight:8s} {'evet' if x.default else '-':10s} {'evet' if x.live else '-':6s} {x.label}")
    from .circuit import ngspice_status
    ng = ngspice_status()
    print(f"\nngspice: {ng or 'kurulu degil (circuit analizi numpy ile yapilir)'}")
    print("Ornek: sipi analyze Kart.sipi.json --analyses si,pdn   |   --analyses all   |   --analyses light")
    print("       sipi analyze Kart.sipi.json --analyses si,circuit --engine ngspice")
    return 0


def cmd_xs(a) -> int:
    kind = a.kind
    job = {"v": 1, "solver": a.solver, "kind": kind, "w": a.w, "t": a.t, "h1": a.h,
           "er1": a.er, "h2": a.h2 if kind == "stripline" else 0.0,
           "er2": (a.er2 or a.er) if kind == "stripline" else 1.0, "s": a.s}
    if kind == "stripline" and not a.h2:
        print("stripline icin --h2 (iz ustu dielektrik) gerekli", file=sys.stderr)
        return 2
    print(json.dumps(run_xs(job), indent=1))
    return 0


def cmd_openems(a) -> int:
    from .solvers.openems_adapter import line_params, write_line_script
    over = {"f_max_ghz": a.fmax, "len_mm": a.len}
    params = line_params(a.kind, w=a.w, t=a.t, h1=a.h, er1=a.er, h2=a.h2 or 0.0,
                         er2=a.er2 or a.er, s=a.s, mode=a.mode, tag="cli", **over)
    p = write_line_script(Path(a.out), params,
                          f"{a.kind} w={a.w} h={a.h} t={a.t} er={a.er} mode={a.mode}")
    print(f"openEMS betigi yazildi: {p}\nCalistirmak icin (openEMS kurulu Python ile): python {p}")
    return 0


def cmd_openems_validate(a) -> int:
    from .ems_validate import main_cli
    return main_cli(a)


def cmd_overlay(a) -> int:
    from .overlay import run
    return run(Path(a.target) if a.target else None, rules=a.rules, solver=a.solver, jobs=a.jobs, analyze=not a.no_analyze)


def cmd_emcheck(a) -> int:
    from .emcheck import run
    from .solvers.extools import ToolMissing, find
    missing = [t for t in ("fastercap", "fasthenry", "ngspice") if not find(t)]
    if missing:
        print("emcheck su araclari istiyor, bulunamadi: " + ", ".join(missing))
        print("KUR_EMTOOLS.bat ile kurun ya da emtools.json'a yolunu yazin (KURULUM_EMTOOLS.md).")
        return 2
    rules = load_rules(a.rules)
    board = load_altium_json(a.board, rules)
    pdn = json.loads(Path(a.pdn).read_text(encoding="utf-8")) if a.pdn else None
    out = Path(a.out or Path(a.board).with_suffix("").with_suffix("").name + "_emcheck")
    try:
        run(board, rules, out, pdn=pdn, bitrate=a.bitrate * 1e9, openems_python=a.openems_python,
            antipad=a.antipad, return_pitch=a.return_pitch)
    except ToolMissing as e:
        print(e)
        return 2
    print((out / "EMCHECK.md").read_text(encoding="utf-8"))
    print(f"Sonuclar: {out}")
    return 0


def cmd_emtools(a) -> int:
    from .solvers import extools
    found = {}
    for tool in ("fastercap", "fasthenry", "ngspice"):
        p = extools.find(tool)
        print(f"{tool:10s} {p or '-':60s} {extools.version(tool) or 'bulunamadi'}")
        if p:
            found[tool] = p
    if a.write:
        Path(a.write).write_text(json.dumps(found, indent=1), encoding="utf-8")
        print(f"Yazildi: {a.write}")
    return 0 if len(found) == 3 else 1


def cmd_serve(a) -> int:
    import uvicorn
    from .server import app
    uvicorn.run(app, host=a.host, port=a.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="sipi", description="Altium SI/PI analiz kontrolcusu")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("analyze", help="Altium JSON ciktisini (ya da KiCad .kicad_pcb kartini) analiz et")
    p.add_argument("board")
    p.add_argument("--rules")
    p.add_argument("--out")
    p.add_argument("--solver", choices=["fd2d", "analytic"], default="fd2d")
    p.add_argument("--all-nets", action="store_true")
    p.add_argument("--jobs", type=int, default=0)
    p.add_argument("--fail-on-violation", action="store_true")
    p.add_argument("--analyses", default=None,
                   help="virgulle: si,via,eye,pdn,emc,circuit,parasitic,fullwave | light | all "
                        "(varsayilan: si,via,eye,pdn,emc). Liste: sipi analyses")
    p.add_argument("--pdn", default=None, help="PDN tanimi; verilmezse kartin yanindaki pdn.json")
    p.add_argument("--bitrate", type=float, default=None, help="goz icin Gb/s (varsayilan rules.bitrate_gbps)")
    p.add_argument("--openems-python", default=None, help="fullwave icin openEMS kurulu Python")
    p.add_argument("--engine", choices=["auto", "ngspice", "numpy"], default="auto",
                   help="devre analizi (circuit) motoru; ngspice yoksa numpy ile devam eder")
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("analyses", help="Analiz tiplerini listele")
    p.set_defaults(func=cmd_analyses)

    p = sub.add_parser("watch", help="Klasordeki *.sipi.json degisikliklerini izle")
    p.add_argument("folder")
    p.add_argument("--rules")
    p.add_argument("--solver", choices=["fd2d", "analytic"], default="fd2d")
    p.add_argument("--jobs", type=int, default=0)
    p.add_argument("--analyses", default=None,
                   help="canli modda calisacaklar (varsayilan hafifler: si,via,pdn,emc); panel secimi onceliklidir")
    p.add_argument("--engine", choices=["auto", "ngspice", "numpy"], default=None,
                   help="devre analizi motoru; panel secimi onceliklidir")
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser("xs", help="Tek bir kesit hesapla")
    p.add_argument("--kind", choices=["microstrip", "stripline"], default="microstrip")
    p.add_argument("--w", type=float, required=True)
    p.add_argument("--h", type=float, required=True, help="iz alti dielektrik (mm)")
    p.add_argument("--h2", type=float, help="stripline: iz ustu dielektrik (mm)")
    p.add_argument("--t", type=float, default=0.035)
    p.add_argument("--er", type=float, required=True)
    p.add_argument("--er2", type=float)
    p.add_argument("--s", type=float, help="diferansiyel/kuplaj icin kenar-kenar aralik (mm)")
    p.add_argument("--solver", choices=["fd2d", "analytic", "fastercap"], default="fd2d")
    p.set_defaults(func=cmd_xs)

    p = sub.add_parser("openems", help="3D microstrip dogrulama betigi uret (openEMS)")
    p.add_argument("--w", type=float, required=True)
    p.add_argument("--h", type=float, required=True)
    p.add_argument("--t", type=float, default=0.035)
    p.add_argument("--er", type=float, required=True)
    p.add_argument("--tan-d", type=float, default=0.02)
    p.add_argument("--len", type=float, default=12.0)
    p.add_argument("--fmax", type=float, default=10.0)
    p.add_argument("--kind", choices=["microstrip", "stripline"], default="microstrip")
    p.add_argument("--h2", type=float, default=None, help="stripline: ust dielektrik kalinligi (mm)")
    p.add_argument("--er2", type=float, default=None, help="stripline: ust dielektrik er")
    p.add_argument("--s", type=float, default=None, help="cift hat aralik (mm)")
    p.add_argument("--mode", choices=["single", "even", "odd"], default="single")
    p.add_argument("--out", default="hat_openems.py")
    p.set_defaults(func=cmd_openems)

    p = sub.add_parser("openems-dogrula", help="Karttaki hatlari fd2d, analitik ve openEMS ile karsilastir")
    p.add_argument("board", help="<Board>.sipi.json")
    p.add_argument("--rules", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--python", default="python", help="openEMS kurulu Python (or. .venv-ems\\Scripts\\python.exe)")
    p.add_argument("--refine", action="store_true", help="ince mesh ile ikinci kosu (mesh yakinsama kontrolu)")
    p.add_argument("--threads", type=int, default=0)
    p.set_defaults(func=cmd_openems_validate)

    p = sub.add_parser("overlay", help="Altium'un ustunde duran saydam sonuc paneli")
    p.add_argument("target", nargs="?", help="kart klasoru (izler ve analiz eder) veya results.json; "
                   "verilmezse klasor secme penceresi acilir")
    p.add_argument("--rules")
    p.add_argument("--solver", choices=["fd2d", "analytic"], default="fd2d")
    p.add_argument("--jobs", type=int, default=0)
    p.add_argument("--no-analyze", action="store_true", help="yalnizca goster, analiz calistirma")
    p.set_defaults(func=cmd_overlay)

    p = sub.add_parser("emcheck", help="FasterCap, FastHenry, ngspice ve openEMS ile capraz kontrol")
    p.add_argument("board", help="<Board>.sipi.json")
    p.add_argument("--rules", default=None)
    p.add_argument("--pdn", default=None, help="PDN tanimi (ornek: examples/pdn_demo.json)")
    p.add_argument("--out", default=None)
    p.add_argument("--bitrate", type=float, default=3.2, help="goz diyagrami icin Gb/s")
    p.add_argument("--openems-python", default=None, help="openEMS kurulu Python; verilirse via 3D dogrulanir")
    p.add_argument("--antipad", type=float, default=None, help="mm; verilmezse pad + 0.3")
    p.add_argument("--return-pitch", type=float, default=1.0, help="donus via'si uzakligi, mm")
    p.set_defaults(func=cmd_emcheck)

    p = sub.add_parser("emtools", help="Harici EM araclarini bul ve surumlerini goster")
    p.add_argument("--write", default=None, help="bulunan yollari bu JSON dosyasina yaz (emtools.json)")
    p.set_defaults(func=cmd_emtools)

    p = sub.add_parser("serve", help="HTTP API (FastAPI)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    p.set_defaults(func=cmd_serve)

    a = ap.parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
