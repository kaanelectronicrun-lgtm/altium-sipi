"""openEMS betigi goreli bir cikti klasorunden de calismali (yama 02)."""
import json
import sys
from pathlib import Path

from sipi.ems_validate import _run_ems


def test_run_ems_relative_script(tmp_path, monkeypatch):
    work = tmp_path / "cikti" / "openems"
    work.mkdir(parents=True)
    (work / "z0_0.py").write_text(
        "import json\nprint(json.dumps({'z': 50.0, 'eps_eff': 3.1, 'cells': 1}))\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    r = _run_ems(sys.executable, Path("cikti/openems/z0_0.py"), log=lambda *a: None)
    assert r["z"] == 50.0 and r["eps_eff"] == 3.1
