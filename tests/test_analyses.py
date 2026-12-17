"""Analiz tipleri ve secimi (si, via, eye, pdn, emc; agirlar arac yoksa hata mesaji verir)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from sipi import analyses as A
from sipi import cli
from tests.test_pipeline import EX, _demo


def test_parse_and_defaults():
    assert A.parse(None) == ["si", "via", "eye", "pdn", "emc"]
    assert "circuit" in A.ANALYSES and "circuit" not in A.parse(None) and "circuit" in A.parse("light")
    assert A.parse(None, live=True) == ["si", "via", "pdn", "emc"]
    assert A.parse("pdn,si") == ["si", "pdn"]
    assert set(A.parse("all")) == set(A.ANALYSES)
    assert not set(A.parse("light")) & set(A.HEAVY)
    with pytest.raises(ValueError):
        A.parse("si,bogus")


def test_light_analyses_on_demo(tmp_path):
    board, rules = _demo(tmp_path)
    pdn = json.loads((EX / "pdn_demo.json").read_text(encoding="utf-8"))
    res = A.run(board, rules, tmp_path / "o", keys=A.parse("light"), pdn=pdn, cache_dir=tmp_path / ".c",
                log=lambda *_: None)
    ex = res["extra"]
    v = ex["via"][0]
    assert v["count"] == 2 and 0.1 < v["l_nh"] < 0.3 and 0.05 < v["c_pf"] < 0.3   # EMCHECK: 0.153 nH, 0.129 pF
    assert all(80 < e["eye_height_pct"] <= 100 for e in ex["eye"])
    assert "Kayıplar dahil" in ex["eye"][0]["note"]
    p = ex["pdn"]
    assert p["z_target_mohm"] == 165.0 and not p["passes"]
    assert abs(p["plane_c_nf"] - 0.093) < 0.01                                      # EMCHECK ile ayni
    types = {x["type"] for x in res["violations"]}
    assert {"impedance", "crosstalk", "pdn", "emc"} <= types
    assert res["summary"]["violations"] == len(res["violations"])
    saved = json.loads((tmp_path / "o" / "results.json").read_text(encoding="utf-8"))
    assert saved["analyses"]["enabled"] == A.parse("light")


def test_pdn_missing_is_reported(tmp_path):
    board, rules = _demo(tmp_path)
    res = A.run(board, rules, tmp_path / "o", keys=["pdn"], log=lambda *_: None)
    assert "pdn.json" in res["extra"]["pdn"]["error"]
    assert res["nets"] == []                           # si istenmedi


def test_heavy_without_tools_gives_message(tmp_path, monkeypatch):
    from sipi.solvers import extools
    monkeypatch.setattr(extools, "find", lambda t: None)
    monkeypatch.setattr(extools, "version", lambda t: None)
    board, rules = _demo(tmp_path)
    res = A.run(board, rules, tmp_path / "o", keys=["si", "parasitic", "fullwave"], cache_dir=tmp_path / ".c",
                log=lambda *_: None)
    assert res["extra"]["parasitic"]["ok"] is False and "bulunamadi" in res["extra"]["parasitic"]["error"]
    assert "openEMS" in res["extra"]["fullwave"]["error"]


def test_cli_analyses_flag(tmp_path, capsys):
    _demo(tmp_path)
    b = tmp_path / "demo_6L.sipi.json"
    shutil.copy(EX / "demo_6L.sipi.json", b)
    shutil.copy(EX / "pdn_demo.json", tmp_path / "pdn.json")          # kartin yanindaki pdn.json bulunur
    rc = cli.main(["analyze", str(b), "--rules", str(EX / "rules.json"), "--out", str(tmp_path / "o"),
                   "--analyses", "si,pdn"])
    out = capsys.readouterr().out
    assert rc == 0 and "[pdn]" in out and "Analizler: si" in out
    assert cli.main(["analyze", str(b), "--analyses", "nope"]) == 2
    assert cli.main(["analyses"]) == 0
    assert "fullwave" in capsys.readouterr().out


def test_watcher_run_once_uses_live_set(tmp_path):
    from sipi.watcher import run_once
    _demo(tmp_path)
    b = tmp_path / "demo_6L.sipi.json"
    shutil.copy(EX / "demo_6L.sipi.json", b)
    shutil.copy(EX / "rules.json", tmp_path / "rules.json")
    res = run_once(b, None, log=lambda *_: None)
    assert res["analyses"]["enabled"] == A.default_set(live=True)
    assert (tmp_path / "demo_6L_sipi" / "results.json").exists()
