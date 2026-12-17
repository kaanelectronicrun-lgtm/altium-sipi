"""KiCad tarafindan gelen iki yamanin testleri."""
import sys

from sipi.cli import main
from sipi.controller import _safe, analyze
from tests.test_pipeline import _demo


def test_safe_names_unique_and_without_dots():
    assert _safe("DDR_DQ0") == "DDR_DQ0"                  # sade adlar degismez
    a, b = _safe("/D+"), _safe("/D-")
    assert a != b
    assert "." not in _safe("+3.3V")
    assert _safe("+3.3V") == _safe("+3.3V")               # kararli


def test_diff_pair_legs_not_counted_as_crosstalk(tmp_path):
    board, rules = _demo(tmp_path)
    rules.crosstalk[0].net_patterns.append("USB_*")       # USB_D_P / USB_D_N ayni kurala girsin
    res = analyze(board, rules, tmp_path / "out", cache_dir=tmp_path / ".c", log=lambda *a: None)
    pairs = {frozenset((x["net_a"], x["net_b"])) for x in res["crosstalk"]}
    assert frozenset(("USB_D_P", "USB_D_N")) not in pairs
    assert frozenset(("CLK_25M", "SPI_MOSI")) in pairs


def test_kicad_pcb_without_kicad_sipi_gives_clear_error(tmp_path, monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "kicad_sipi", None)  # kurulu degilmis gibi
    f = tmp_path / "Kart.kicad_pcb"
    f.write_text("(kicad_pcb)")
    assert main(["analyze", str(f)]) == 2
    assert "kicad-sipi" in capsys.readouterr().err
