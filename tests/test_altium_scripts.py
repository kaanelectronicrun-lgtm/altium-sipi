"""Altium betiklerinin tutarliligi (Altium'da calistirilamaz; yalniz metin kontrolu).
Ayni Script Project'teki betikler global ad alanini paylasir: global degisken/prosedur adlari cakismamali."""
from __future__ import annotations

import re
from pathlib import Path

ALT = Path(__file__).resolve().parents[1] / "altium"
UNITS = ["ExportSIPI", "SIPIListener", "SIPILive"]


def _src(n):
    return (ALT / f"{n}.pas").read_text(encoding="latin-1")


def _globals(src: str) -> set[str]:
    """Kolon 0'daki global Var bloklari (bir Function/Procedure basligindan sonra gelmeyenler) ve prosedur adlari."""
    out, in_header, in_var = set(), False, False
    for line in src.splitlines():
        m = re.match(r"(?:Function|Procedure)\s+([\w.]+)\s*[(;:]", line, re.I)
        if m:
            in_header, in_var = True, False
            if "." not in m.group(1):
                out.add(m.group(1).lower())
            continue
        if re.match(r"Begin\b", line, re.I):
            in_header = in_var = False
            continue
        if re.match(r"Var\s*$", line, re.I):
            in_var = not in_header
            continue
        if in_var:
            if line[:1] in (" ", "\t") and ":" in line:
                for name in line.split(":")[0].split(","):
                    out.add(name.strip().lower())
            elif line.strip():
                in_var = False
    return out


def test_no_name_clashes_between_scripts():
    seen: dict[str, str] = {}
    for u in UNITS:
        for g in _globals(_src(u)):
            assert g not in seen, f"{g} hem {seen[g]} hem {u} icinde"
            seen[g] = u
    assert {"exportsipi", "sipiwriteboard", "startlistener", "processbridge", "startlive", "stoplive"} <= set(seen)


def test_live_uses_shared_helpers_and_form_events_exist():
    live = _src("SIPILive")
    assert "SIPIWriteBoard(" in live and "ProcessBridge(" in live and "LastSeq" in live
    for u in ("SIPIListener", "SIPILive"):
        dfm = (ALT / f"{u}.dfm").read_text(encoding="latin-1")
        pas = _src(u)
        for ev in re.findall(r"On\w+ = (\w+)", dfm):
            assert re.search(rf"\.{ev}\s*\(", pas), f"{u}.dfm olayi {ev} .pas icinde yok"
    for u in UNITS:
        raw = (ALT / f"{u}.pas").read_bytes()
        assert all(b < 128 for b in raw), f"{u}.pas ASCII olmali"
