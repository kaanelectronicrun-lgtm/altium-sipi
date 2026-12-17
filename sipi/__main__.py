"""python -m sipi ...  ve paketlenmis exe icin giris noktasi.

pythonw.exe / pencereli exe ile calisirken konsol yoktur (sys.stdout None).
O durumda cikti ve hatalar  %LOCALAPPDATA%\\altium-sipi\\sipi.log  dosyasina yazilir
ve beklenmeyen bir hata kucuk bir mesaj kutusuyla gosterilir.
"""
from __future__ import annotations

import multiprocessing
import os
import sys
import traceback
from pathlib import Path


def _log_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "state")
    d = Path(base) / "altium-sipi"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _show_error(text: str) -> None:
    try:
        from PySide6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication([])
        QMessageBox.critical(None, "altium-sipi", text)
    except Exception:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, "altium-sipi", 0x10)


def main(argv: list[str] | None = None) -> int:
    multiprocessing.freeze_support()   # paketlenmis exe'de isci surecleri icin gerekli
    windowed = sys.stdout is None or sys.stderr is None
    if windowed:
        log = open(_log_dir() / "sipi.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = log
    from .cli import main as cli_main
    try:
        return cli_main(argv)
    except SystemExit as e:
        return int(e.code or 0) if isinstance(e.code, int) or e.code is None else 1
    except Exception:
        tb = traceback.format_exc()
        print(tb, file=sys.stderr)
        if windowed:
            _show_error("Beklenmeyen bir hata oldu. Ayrıntılar:\n"
                        f"{_log_dir() / 'sipi.log'}\n\n{tb.strip().splitlines()[-1]}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
