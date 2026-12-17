"""Panel -> Altium secim koprusu.

Panelde bir ihlale tiklaninca bu modul PcbDoc'un yanina kucuk bir metin dosyasi
yazar:  <KartAdi>.sipi.select.txt

    satir 1 : sira numarasi (her tiklamada artar; Altium ayni istegi iki kez islemez)
    satir 2+: secilecek net adlari, her satira bir tane

Altium tarafinda altium/SIPIListener.pas bu dosyayi yarim saniyede bir okur,
netleri secer ve ekrani onlara yakinlastirir. Dosya ANSI (Windows kod sayfasi)
yazilir cunku DelphiScript TStringList.LoadFromFile ANSI okur.
"""
from __future__ import annotations

import locale
import os
import sys
import time
from pathlib import Path, PureWindowsPath


def _ansi_encoding() -> str:
    if sys.platform == "win32":
        return locale.getpreferredencoding(False) or "cp1254"
    return "cp1254"


def select_file_for(source: str, results_path: Path | None = None) -> Path:
    """results.json icindeki 'source' (PcbDoc yolu) icin kopru dosyasinin yolu.

    Altium tarafi ChangeFileExt(Board.FileName, '.sipi.select.txt') kullanir,
    burada da ayni kural uygulanir. Kaynak yolu bu makinede yoksa (ornek kart),
    results.json'un bulundugu klasorun bir ustune yazilir.
    """
    if source:
        p = Path(source) if sys.platform == "win32" else Path(PureWindowsPath(source).as_posix())
        if p.is_absolute() and p.parent.exists():
            return p.with_suffix(".sipi.select.txt")
    base = results_path.parent.parent if results_path else Path.cwd()
    stem = PureWindowsPath(source).stem if source else "board"
    return base / f"{stem}.sipi.select.txt"


def write_selection(path: Path, nets: list[str]) -> int:
    seq = int(time.time() * 1000)
    text = "\r\n".join([str(seq), *nets]) + "\r\n"
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(text.encode(_ansi_encoding(), errors="replace"))
    os.replace(tmp, path)
    return seq


def read_selection(path: Path) -> tuple[int, list[str]]:
    lines = path.read_bytes().decode(_ansi_encoding(), errors="replace").splitlines()
    return int(lines[0]), [l for l in lines[1:] if l]


# --------------------------------------------------------------------------- Altium -> panel (secili net)
# Altium'daki SIPILive.pas, kullanici bir net/iz secince PcbDoc'un yanina
#   <KartAdi>.sipi.focus.txt   (satir 1: sira no, satir 2+: secili netler)
# yazar. Panel bu dosyayi izler ve secili netin sonuclarini gosterir.

def focus_file_for(source: str, results_path: Path | None = None) -> Path:
    p = select_file_for(source, results_path)
    return p.with_name(p.name[: -len(".select.txt")] + ".focus.txt")


def read_focus(path: Path) -> tuple[str, list[str]] | None:
    """Doner: (sira, netler) ya da dosya yok/okunamiyorsa None."""
    try:
        lines = path.read_bytes().decode(_ansi_encoding(), errors="replace").splitlines()
    except OSError:
        return None
    if not lines:
        return None
    return lines[0].strip(), [l.strip() for l in lines[1:] if l.strip()]
