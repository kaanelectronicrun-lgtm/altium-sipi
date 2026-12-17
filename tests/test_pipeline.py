import ast
import json
import subprocess
import sys
from pathlib import Path

import skrf as rf

from sipi.controller import analyze
from sipi.loader import load_altium_json, load_rules

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"


def _demo(tmp_path):
    subprocess.run([sys.executable, str(EX / "make_demo.py")], check=True, capture_output=True)
    rules = load_rules(EX / "rules.json")
    return load_altium_json(EX / "demo_6L.sipi.json", rules), rules


def test_demo_end_to_end_and_incremental(tmp_path):
    board, rules = _demo(tmp_path)
    res = analyze(board, rules, tmp_path, log=lambda *_: None)
    types = sorted(v["type"] for v in res["violations"])
    assert types == ["crosstalk", "impedance"]
    assert any(v["net"] == "DDR_DQ1" for v in res["violations"])
    pair = res["diff_pairs"][0]
    assert 81 < pair["z_diff"] < 99
    ntw = rf.Network(str(tmp_path / "touchstone" / "DDR_DQ0.s2p"))
    assert ntw.nports == 2
    assert (tmp_path / "report.html").exists()

    res2 = analyze(board, rules, tmp_path, log=lambda *_: None)
    assert res2["summary"]["xs_solved"] == 0
    assert res2["summary"]["changed_nets"] == 0


def test_loader_reads_cp1254_and_filters_noncopper(tmp_path):
    raw = json.loads((EX / "demo_6L.sipi.json").read_text()) if (EX / "demo_6L.sipi.json").exists() else None
    if raw is None:
        _demo(tmp_path)
        raw = json.loads((EX / "demo_6L.sipi.json").read_text())
    raw["tracks"].append({"net": "ŞASE_GİRİŞ", "layer": "Top Layer", "x1": 0, "y1": 50, "x2": 5, "y2": 50, "w": 0.2})
    raw["tracks"].append({"net": "", "layer": "Top Overlay", "x1": 0, "y1": 0, "x2": 5, "y2": 0, "w": 0.2})
    p = tmp_path / "tr.sipi.json"
    p.write_bytes(json.dumps(raw, ensure_ascii=False).encode("cp1254"))
    b = load_altium_json(p)
    assert "ŞASE_GİRİŞ" in b.net_names()
    assert all(t.layer != "Top Overlay" for t in b.tracks)


def test_openems_msl_wrapper_is_valid_python(tmp_path):
    from sipi.solvers.openems_adapter import write_msl_script
    p = write_msl_script(tmp_path / "m.py", w=0.3, h=0.2, t=0.035, er=4.3, tan_d=0.02, length=20, f_max_ghz=10)
    ast.parse(p.read_text())


def test_cli_xs(capsys):
    from sipi.cli import main
    assert main(["xs", "--w", "0.17", "--h", "0.1", "--er", "4.1"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert 47 < out["z0"] < 53


def test_via_add_remove_move_marks_net_changed(tmp_path):
    """Via ekleme, silme ve tasima netin ozetine girer: artimli analiz o neti yeniden hesaplar."""
    from sipi.model import Via
    board, rules = _demo(tmp_path)
    analyze(board, rules, tmp_path, log=lambda *_: None)
    t = board.tracks_of("CLK_25M")[0]

    added = board.model_copy(deep=True)
    added.vias.append(Via(net="CLK_25M", x=t.x2, y=t.y2, hole=0.3, diameter=0.6,
                          from_layer=t.layer, to_layer=added.vias[0].to_layer))
    r = analyze(added, rules, tmp_path, log=lambda *_: None)
    assert r["summary"]["changed_nets"] == 1
    assert next(n for n in r["nets"] if n["net"] == "CLK_25M")["vias"] == 1

    moved = added.model_copy(deep=True)
    moved.vias[-1] = moved.vias[-1].model_copy(update={"x": moved.vias[-1].x + 0.5})
    r = analyze(moved, rules, tmp_path, log=lambda *_: None)
    assert r["summary"]["changed_nets"] == 1
    assert r["summary"]["changed"] == ["CLK_25M"]

    r = analyze(board, rules, tmp_path, log=lambda *_: None)       # via silindi
    assert r["summary"]["changed_nets"] == 1
    assert next(n for n in r["nets"] if n["net"] == "CLK_25M")["vias"] == 0
    r = analyze(board, rules, tmp_path, log=lambda *_: None)
    assert r["summary"]["changed_nets"] == 0


def test_changed_and_priority_nets_come_first_in_eye(tmp_path):
    """Canli modda duzenlenen net, goz analizinin net sinirina takilmadan once hesaplanir."""
    from sipi import analyses as A
    from sipi.model import Via
    board, rules = _demo(tmp_path)
    A.run(board, rules, tmp_path, keys=["si", "eye"], log=lambda *_: None)
    t = board.tracks_of("CLK_25M")[0]
    board.vias.append(Via(net="CLK_25M", x=t.x2, y=t.y2, hole=0.3, diameter=0.6,
                          from_layer=t.layer, to_layer=board.vias[0].to_layer))
    r = A.run(board, rules, tmp_path, keys=["si", "eye"], log=lambda *_: None)
    assert r["extra"]["eye"][0]["net"] == "CLK_25M"
    other = next(n["net"] for n in r["nets"] if n["net"] != "CLK_25M")
    r = A.run(board, rules, tmp_path, keys=["si", "eye"], priority_nets=[other], log=lambda *_: None)
    assert r["extra"]["eye"][0]["net"] == other
