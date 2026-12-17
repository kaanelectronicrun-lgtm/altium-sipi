"""Panel koprusu ve saydam panel testleri (panel testi PySide6 yoksa atlanir)."""
import json
import os
from pathlib import Path

import pytest

from sipi.bridge import read_selection, select_file_for, write_selection


def test_bridge_roundtrip_ansi_crlf(tmp_path):
    f = tmp_path / "Kart.sipi.select.txt"
    seq = write_selection(f, ["DDR_DQ1", "ŞASİ_GND"])
    raw = f.read_bytes()
    assert raw.endswith(b"\r\n") and b"\r\n" in raw
    raw.decode("cp1254")  # ANSI (Turkce kod sayfasi) olarak okunabilmeli
    s, nets = read_selection(f)
    assert s == seq and nets == ["DDR_DQ1", "ŞASİ_GND"]
    assert not f.with_suffix(".tmp").exists()


def test_bridge_path_next_to_pcbdoc_or_fallback(tmp_path):
    pcb = tmp_path / "Kart.PcbDoc"
    pcb.write_text("x")
    assert select_file_for(str(pcb)) == tmp_path / "Kart.sipi.select.txt"
    res = tmp_path / "Kart_sipi" / "results.json"
    # Kaynak bu makinede yoksa: results.json klasorunun bir ustu
    assert select_file_for(r"C:\Yok\Baska.PcbDoc", res) == tmp_path / "Baska.sipi.select.txt"
    assert select_file_for("Goreli.PcbDoc", res) == tmp_path / "Goreli.sipi.select.txt"


def test_overlay_populates_and_sends(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    monkeypatch.setenv("HOME", str(tmp_path))  # QSettings gercek kullaniciya yazmasin
    from PySide6.QtWidgets import QApplication
    from sipi.controller import analyze
    from sipi.overlay import Overlay
    from tests.test_pipeline import _demo

    board, rules = _demo(tmp_path)
    out = tmp_path / "demo_6L_sipi"
    analyze(board, rules, out, cache_dir=tmp_path / ".cache")
    res = out / "results.json"
    data = json.loads(res.read_text(encoding="utf-8"))
    pcb = tmp_path / "demo_6L.PcbDoc"
    pcb.write_text("x")
    data["source"] = str(pcb)
    res.write_text(json.dumps(data), encoding="utf-8")

    app = QApplication.instance() or QApplication([])
    w = Overlay(res)
    w.reload()
    assert w.viol.count() == 2
    item = w.viol.item(0)
    nets = item.data(0x0100)  # Qt.UserRole
    assert nets
    w._on_violation(item)
    seq, got = read_selection(tmp_path / "demo_6L.sipi.select.txt")
    assert got == nets
    assert app.clipboard().text() == nets[0]
    w.set_click_through(True)
    assert w.btn_through.isChecked()
    w.set_click_through(False)
    w.close()


def test_overlay_follows_new_board_in_folder(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    monkeypatch.setenv("HOME", str(tmp_path))
    from PySide6.QtWidgets import QApplication
    from sipi.controller import analyze
    from sipi.overlay import Overlay, _resolve
    from tests.test_pipeline import _demo

    app = QApplication.instance() or QApplication([])
    folder = tmp_path / "Kart"
    folder.mkdir()
    res, watched = _resolve(folder)
    w = Overlay(res, watched)
    assert "ExportSIPI" in w.summary.text()          # henuz kart yok
    board, rules = _demo(tmp_path)
    (folder / "demo_6L.sipi.json").write_text("{}")   # Altium disa aktardi
    analyze(board, rules, folder / "demo_6L_sipi", cache_dir=tmp_path / ".cache")
    w.reload()
    assert w.results_path == folder / "demo_6L_sipi" / "results.json"
    assert w.viol.count() == 2
    w.close()


def test_module_entry_runs_cli(capsys):
    from sipi.__main__ import main
    assert main(["xs", "--w", "0.15", "--h", "0.1", "--er", "4.2"]) == 0
    assert '"z0"' in capsys.readouterr().out


def test_click_through_keeps_a_way_back(tmp_path, monkeypatch):
    """Arkaya gecirme modunda baslik seridi (Geri al, x) tiklanabilir kalmali."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    monkeypatch.setenv("HOME", str(tmp_path))
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from sipi.overlay import Overlay, make_tray

    app = QApplication.instance() or QApplication([])
    w = Overlay(tmp_path / "results.json")
    w.show()
    w.set_click_through(True)
    assert w.windowFlags() & Qt.WindowTransparentForInput
    assert w.bar.isVisible()
    assert not (w.bar.windowFlags() & Qt.WindowTransparentForInput)
    assert w.bar.geometry().topLeft() == w.frameGeometry().topLeft()
    assert w.bar.width() == w.width()
    w.move(w.pos().x() + 15, w.pos().y() + 5)
    app.processEvents()
    assert w.bar.pos() == w.frameGeometry().topLeft()
    w.bar.btn_back.click()
    assert not (w.windowFlags() & Qt.WindowTransparentForInput)
    assert not w.bar.isVisible()
    assert not w.btn_through.isChecked()

    quits = []
    monkeypatch.setattr(app, "quit", lambda: quits.append(1))
    w.set_click_through(True)
    w.bar.btn_close.click()
    assert quits == [1]
    tray = make_tray(app, w)
    if tray is not None:      # offscreen'de tepsi genelde yok
        assert w.quit_action.text() == "Kapat"
    else:
        assert "tepsi" in w.hint.text().lower()
    w.set_hotkey_state(False, 1409)
    assert "Ctrl+Alt+S" in w.hint.text() and not w.hint.isHidden()
    w.set_hotkey_state(True)
    assert w.hint.isHidden()
    w.close()


def test_focus_from_altium_and_analysis_menu(tmp_path, monkeypatch):
    """Altium'un yazdigi .sipi.focus.txt paneli secili nete goturur; analiz menusu ayari yazar."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)
    monkeypatch.setenv("HOME", str(tmp_path))
    from PySide6.QtWidgets import QApplication
    from sipi import analyses as A
    from sipi.bridge import focus_file_for
    from sipi.overlay import Overlay
    from tests.test_pipeline import _demo

    app = QApplication.instance() or QApplication([])
    folder = tmp_path / "Kart"
    folder.mkdir()
    board, rules = _demo(tmp_path)
    (folder / "demo_6L.sipi.json").write_text("{}")
    out = folder / "demo_6L_sipi"
    A.run(board, rules, out, keys=["si", "via", "eye", "emc"], cache_dir=tmp_path / ".c")
    res = out / "results.json"
    data = json.loads(res.read_text(encoding="utf-8"))
    pcb = folder / "demo_6L.PcbDoc"
    pcb.write_text("x")
    data["source"] = str(pcb)
    res.write_text(json.dumps(data), encoding="utf-8")

    w = Overlay(res, folder)
    w.reload()
    assert "Via" in w.extra_lbl.text() and "Göz" in w.extra_lbl.text()
    ff = focus_file_for(str(pcb), res)
    assert ff.name == "demo_6L.sipi.focus.txt"
    ff.write_bytes(b"1\r\nCLK_25M\r\n")
    w.reload()                                   # ilk okuma: eski secim gosterilmez
    assert w.focus_nets == []
    ff.write_bytes(b"2\r\nCLK_25M\r\n")
    w.reload()
    assert w.focus_nets == ["CLK_25M"]
    assert w.tabs.currentWidget() is w.focus_w
    txt = w.focus_lbl.text()
    assert "Z0" in txt and "SPI_MOSI" in txt     # crosstalk komsusu da listelenir
    assert w.tdr.curves and w.tdr.target == 50.0

    w._build_an_menu()
    w.set_analysis("eye", True)
    w.set_heavy("parasitic", True)
    w.run_heavy()
    cfg = A.load_config(folder)
    assert "eye" in cfg["enabled"] and cfg["heavy"] == ["parasitic"] and cfg["heavy_seq"] == 1
    labels = [a.text() for a in w.an_menu.actions()]
    assert any(t.startswith("numpy") for t in labels) and any("Devre analizi" in t for t in labels)
    w._ng_ver = None                                 # ngspice yokmus gibi
    w.set_engine("ngspice")
    assert A.load_config(folder)["engine"] == "ngspice"
    assert w.engine_hint.isVisibleTo(w) and "numpy" in w.engine_hint.text()
    w.set_engine("numpy")
    assert not w.engine_hint.isVisibleTo(w)
    w.close()
