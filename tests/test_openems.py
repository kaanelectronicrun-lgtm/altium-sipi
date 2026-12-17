"""openEMS adaptoru: betik uretimi ve mod -> kuplaj donusumu (openEMS kurulu olmadan)."""
import ast
import json

import pytest

from sipi.solvers import fd2d
from sipi.solvers.openems_adapter import coupled_from_modes, line_params, write_line_script
from sipi.ems_validate import _fd2d_modes


@pytest.mark.parametrize("kind,mode,s", [("microstrip", "single", None),
                                         ("stripline", "single", None),
                                         ("microstrip", "even", 0.12),
                                         ("microstrip", "odd", 0.12)])
def test_line_script_is_valid_python(tmp_path, kind, mode, s):
    p = line_params(kind, w=0.15, t=0.035, h1=0.1, er1=4.1, h2=0.2 if kind == "stripline" else 0.0,
                    er2=4.4, s=s, mode=mode, tag="t")
    path = write_line_script(tmp_path / "x.py", p, "test")
    src = path.read_text(encoding="utf-8")
    ast.parse(src)
    assert "@@" not in src
    assert p["fine_um"] <= 0.12 * 1000 / 6 + 1e-9 if s else p["fine_um"] <= 0.15 * 1000 / 8


def test_single_requires_no_spacing():
    with pytest.raises(ValueError):
        line_params("microstrip", w=0.1, t=0.035, h1=0.1, er1=4.1, s=0.1, mode="single")


def test_coupled_from_modes_matches_fd2d():
    """fd2d'nin kendi mod degerlerinden geri hesaplanan NEXT/FEXT, fd2d'ninkiyle ayni olmali."""
    job = {"kind": "microstrip", "w": 0.15, "h1": 0.1, "t": 0.035, "er1": 4.1,
           "h2": 0.0, "er2": 1.0, "s": 0.12}
    m = _fd2d_modes(job)
    c = coupled_from_modes(m["z_even"], m["eps_even"], m["z_odd"], m["eps_odd"])
    assert c["z_diff"] == pytest.approx(m["z_diff"], rel=1e-6)
    assert c["next_coeff"] == pytest.approx(m["next_coeff"], rel=1e-3)
    assert c["fext_factor"] == pytest.approx(m["fext_factor"], rel=1e-3, abs=1e-6)


def test_mask_in_script(tmp_path):
    p = line_params("microstrip", w=0.17, t=0.035, h1=0.1, er1=4.1, sm_t=0.01, sm_er=3.5, tag="m")
    assert p["sm_um"] == 10.0
    src = write_line_script(tmp_path / "m.py", p).read_text(encoding="utf-8")
    assert "soldermask" in src
    # stripline'da maske yok sayilir
    assert line_params("stripline", w=0.16, t=0.018, h1=0.2, er1=4.1, h2=0.2, er2=4.4, sm_t=0.01)["sm_um"] == 0.0
