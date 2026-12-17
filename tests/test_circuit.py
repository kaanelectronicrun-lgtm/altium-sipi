"""Devre analizi (circuit): ngspice ve numpy motorlari ayni sonucu vermeli; ngspice yoksa numpy ile devam."""
from __future__ import annotations

import json

import pytest

from sipi import analyses as A
from sipi import circuit
from sipi import cli
from sipi.solvers import extools
from tests.test_pipeline import EX, _demo

HAVE_NG = extools.find("ngspice") is not None


def _run(tmp_path, engine):
    board, rules = _demo(tmp_path)
    pdn = json.loads((EX / "pdn_demo.json").read_text(encoding="utf-8"))
    return A.run(board, rules, tmp_path / engine, keys=["si", "circuit"], pdn=pdn, engine=engine,
                 cache_dir=tmp_path / ".c", log=lambda *_: None)["extra"]["circuit"]


def test_circuit_numpy(tmp_path):
    c = _run(tmp_path, "numpy")
    assert c["engine"] == "numpy" and c["note"] is None and not c["errors"]
    by = {r["net"]: r for r in c["nets"]}
    dq = by["DDR_DQ0"]
    assert dq["vias"] == 1 and dq["tdr"]["z_min"] < 47          # via kapasitif cukur
    assert 20 < dq["overshoot"]["overshoot_pct"] < 45             # 25 ohm surucu, acik uclu alici
    assert all(90 < r["eye"]["height_pct"] <= 100 for r in c["nets"])
    xt = {tuple(x["nets"]): x for x in c["crosstalk"]}
    assert 20 < xt[("CLK_25M", "SPI_MOSI")]["next_mv"] < 40
    assert c["pdn"]["z_target_mohm"] == 165.0 and not c["pdn"]["passes"]
    assert "Devre analizi" in circuit.html(c)


def test_missing_ngspice_falls_back_to_numpy(tmp_path, monkeypatch):
    real = extools.find
    monkeypatch.setattr(extools, "find", lambda t: None if t == "ngspice" else real(t))
    assert circuit.resolve_engine("ngspice") == ("numpy", "ngspice bulunamadı, numpy ile devam edildi")
    assert circuit.resolve_engine("auto")[0] == "numpy"
    c = _run(tmp_path, "ngspice")
    assert c["engine"] == "numpy" and "bulunamadı" in c["note"] and c["nets"]
    assert "bulunamadı" in circuit.html(c)
    with pytest.raises(ValueError):
        circuit.resolve_engine("hspice")


@pytest.mark.skipif(not HAVE_NG, reason="ngspice kurulu degil")
def test_circuit_ngspice_matches_numpy(tmp_path):
    c = _run(tmp_path, "ngspice")
    assert c["engine"] == "ngspice" and not c["errors"], c["errors"]
    for r in c["nets"]:
        assert r["tdr"].get("ng_vs_numpy_max_ohm", 0) < 1.0
        assert abs(r["overshoot"]["overshoot_pct"] - r["overshoot"]["numpy_overshoot_pct"]) < 1.5
        assert abs(r["eye"]["height_pct"] - r["eye"]["numpy_height_pct"]) < 2
    for x in c["crosstalk"]:
        assert abs(x["next_mv"] - x["numpy_next_mv"]) < 1.0
    assert c["pdn"]["ng_vs_numpy_max_rel"] < 1e-3


def test_cli_engine(tmp_path, capsys):
    import shutil
    b = tmp_path / "demo_6L.sipi.json"
    shutil.copy(EX / "demo_6L.sipi.json", b)
    shutil.copy(EX / "pdn_demo.json", tmp_path / "pdn.json")
    rc = cli.main(["analyze", str(b), "--rules", str(EX / "rules.json"), "--out", str(tmp_path / "o"),
                   "--analyses", "si,circuit", "--engine", "numpy"])
    assert rc == 0
    assert "Devre analizi motoru: numpy" in capsys.readouterr().out
    res = json.loads((tmp_path / "o" / "results.json").read_text(encoding="utf-8"))
    assert res["analyses"]["engine"] == "numpy" and res["extra"]["circuit"]["pdn"]
