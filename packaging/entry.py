"""PyInstaller giris noktasi.

Ayni program iki exe olarak paketlenir:
  sipi.exe        konsollu komut satiri (sipi analyze / watch / xs / serve ...)
  SIPI-Panel.exe  konsolsuz saydam panel. Arguman verilmezse klasor sorar;
                  bir klasor exe'nin uzerine birakilirsa onu acar.
"""
import multiprocessing
import sys
from pathlib import Path

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from sipi.__main__ import main

    argv = sys.argv[1:]
    if Path(sys.executable).stem.lower().startswith("sipi-panel") and (not argv or argv[0] != "overlay"):
        argv = ["overlay", *argv]
    sys.exit(main(argv))
