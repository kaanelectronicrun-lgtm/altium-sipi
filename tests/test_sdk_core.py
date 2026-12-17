"""C# cekirdek (altium/sdk/SipiLive.Core) kontrolu. dotnet yoksa atlanir.
Cekirdegin yazdigi JSON'u Python okur; analiz sonucu orijinal ornekle ayni olmali."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from sipi import analyses as A
from sipi.loader import load_altium_json, load_rules

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"


@pytest.mark.skipif(shutil.which("dotnet") is None, reason="dotnet kurulu degil")
def test_csharp_core_writes_same_board(tmp_path):
    src = tmp_path / "sdk"
    shutil.copytree(ROOT / "altium" / "sdk", src, ignore=shutil.ignore_patterns("bin", "obj"))
    out = tmp_path / "out"
    r = subprocess.run(["dotnet", "run", "--project", str(src / "SipiLive.Check"), "--",
                        str(EX / "demo_6L.sipi.json"), str(out)],
                       capture_output=True, text=True, timeout=600,
                       env={**__import__("os").environ, "DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1"})
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "Tum kontroller gecti." in r.stdout
    rules = load_rules(EX / "rules.json")
    a = A.run(load_altium_json(EX / "demo_6L.sipi.json", rules), rules, tmp_path / "a", keys=["si"],
              cache_dir=tmp_path / ".c", log=lambda *_: None)
    b = A.run(load_altium_json(out / "Kontrol.sipi.json", rules), rules, tmp_path / "b", keys=["si"],
              cache_dir=tmp_path / ".c", log=lambda *_: None)
    assert [(n["net"], n["z_min"], n["z_max"]) for n in a["nets"]] == [(n["net"], n["z_min"], n["z_max"]) for n in b["nets"]]
    assert len(a["violations"]) == len(b["violations"])
