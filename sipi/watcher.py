"""Canli mod: klasorde bir *.sipi.json degisince secili analizleri yeniden calistirir.

Altium'da SIPILive.pas > StartLive karttaki degisikligi birkac saniyede bir yoklar ve
<Kart>.sipi.json'u yeniden yazar (ya da ExportSIPI elle calistirilir). Bu modul dosyayi
gorur, hafif analizleri calistirir ve results.json'u yazar; panel kendini yeniler.
Kesit onbellegi ve net imzalari sayesinde yalnizca degisen kesitler/netler yeniden cozulur.

Hangi analizlerin calisacagi klasordeki sipi_analyses.json'dan okunur (panel yazar):
  {"enabled": ["si", "via", "pdn", "emc"], "heavy": ["parasitic"], "heavy_seq": 3,
   "openems_python": "C:/.../python.exe"}
heavy_seq her artisinda "heavy" listesindeki agir analizler bir kez calisir.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from . import analyses as A
from .loader import load_altium_json, load_rules

DEBOUNCE_S = 0.4      # Altium dosyayi .tmp'ye yazip adini degistirir; kisa bekleme yeterli


def _out_dir(path: Path) -> Path:
    return path.parent / (path.name.replace(".sipi.json", "") + "_sipi")


def run_once(path: Path, rules_path: str | None, solver: str = "fd2d", jobs: int = 0,
             keys: list[str] | None = None, heavy: list[str] | None = None,
             openems_python: str | None = None, engine: str | None = None, log=print) -> dict | None:
    rp = rules_path or (path.parent / "rules.json")
    rules = load_rules(rp if Path(rp).exists() else None)
    try:
        board = load_altium_json(path, rules)
    except Exception as e:  # yarim yazilmis dosya vb.
        log(f"Okunamadi ({e}); bir sonraki degisikligi bekliyorum")
        return None
    keys = list(keys or A.default_set(live=True))
    if heavy:
        keys += [k for k in heavy if k not in keys]
    pdn = A.find_pdn(path) if ("pdn" in keys or "circuit" in keys) else None
    out = _out_dir(path)
    res = A.run(board, rules, out, keys=keys, pdn=pdn, solver=solver, jobs=jobs,
                openems_python=openems_python, engine=engine or "auto", log=log)
    s = res["summary"]
    log(f"[{time.strftime('%H:%M:%S')}] {path.name}: {s['violations']} ihlal, "
        f"{s['changed_nets']} net degisti, {s['seconds']} s ({', '.join(keys)}) -> {out / 'report.html'}")
    return res


def watch(folder: Path, rules_path: str | None, solver: str = "fd2d", jobs: int = 0,
          analyses: str | None = None, stop: threading.Event | None = None, log=print,
          engine: str | None = None) -> None:
    from watchdog.events import FileSystemEventHandler
    from watchdog.observers import Observer

    folder = Path(folder)
    lock = threading.Lock()
    pending: dict[Path, float] = {}
    cli_keys = A.parse(analyses, live=True) if analyses else None

    def current_keys() -> tuple[list[str], dict]:
        cfg = A.load_config(folder)
        cfg.setdefault("engine", engine or "auto")
        keys = cfg.get("enabled") or cli_keys or A.default_set(live=True)
        return [k for k in keys if k in A.ANALYSES and k not in A.HEAVY], cfg

    class Handler(FileSystemEventHandler):
        def _hit(self, p: str) -> None:
            if p.endswith(".sipi.json"):
                with lock:
                    pending[Path(p)] = time.time()

        def on_modified(self, e):
            self._hit(e.src_path)

        def on_created(self, e):
            self._hit(e.src_path)

        def on_moved(self, e):
            self._hit(e.dest_path)

    def latest() -> Path | None:
        boards = sorted(folder.rglob("*.sipi.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        return boards[0] if boards else None

    obs = Observer()
    obs.schedule(Handler(), str(folder), recursive=True)
    obs.start()
    log(f"Izleniyor: {folder} (cikmak icin Ctrl+C)")
    keys, cfg = current_keys()
    last_keys = list(keys)
    last_heavy_seq = cfg.get("heavy_seq", 0)
    last_engine = cfg.get("engine")
    for p in folder.rglob("*.sipi.json"):
        run_once(p, rules_path, solver, jobs, keys, engine=last_engine, log=log)
    try:
        while not (stop and stop.is_set()):
            time.sleep(0.2)
            now = time.time()
            with lock:
                ready = [p for p, t in pending.items() if now - t > DEBOUNCE_S]
                for p in ready:
                    del pending[p]
            keys, cfg = current_keys()
            heavy = None
            if cfg.get("heavy_seq", 0) != last_heavy_seq:
                last_heavy_seq = cfg.get("heavy_seq", 0)
                heavy = [k for k in cfg.get("heavy", []) if k in A.HEAVY] or None
            changed_engine = cfg.get("engine") != last_engine and "circuit" in keys
            last_engine = cfg.get("engine")
            if (keys != last_keys or heavy or changed_engine) and not ready:
                b = latest()
                if b:
                    ready = [b]
            last_keys = list(keys)
            for p in ready:
                run_once(p, rules_path, solver, jobs, keys, heavy=heavy,
                         openems_python=cfg.get("openems_python"), engine=last_engine, log=log)
                heavy = None
    except KeyboardInterrupt:
        pass
    finally:
        obs.stop()
        obs.join()
