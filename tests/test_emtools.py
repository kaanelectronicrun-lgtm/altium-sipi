"""Harici EM araclari icin testler. Arac kurulu degilse ilgili test atlanir (skip)."""
from __future__ import annotations

import math

import numpy as np
import pytest

from sipi.solvers import extools, fd2d
from sipi.solvers import fasthenry as fh
from sipi.solvers import ngspice as ng

HAVE = {t: bool(extools.version(t)) for t in ("fastercap", "fasthenry", "ngspice")}
need = lambda t: pytest.mark.skipif(not HAVE[t], reason=f"{t} kurulu degil")


# ---------------------------------------------------------------- aractan bagimsiz
def test_parse_zc():
    txt = ("Row 1: na to nb\nImpedance matrix for frequency = 1e+09 1 x 1\n"
           "  0.00268581 +4.70963j\n")
    r = fh.parse_zc(txt)
    assert r.freqs[0] == 1e9
    assert abs(r.l_nh[0] - 4.70963 / (2 * math.pi * 1e9) * 1e9) < 1e-9
    assert abs(r.r_mohm[0] - 2.68581) < 1e-6


def test_matched_lossless_line_has_unit_s21():
    f = np.linspace(1e8, 20e9, 50)
    S = ng.s_params([ng.Line.from_z0(50.0, 3.0, 0.02)], f)
    assert np.allclose(np.abs(S[:, 1, 0]), 1.0, atol=1e-9)
    assert np.all(np.abs(S[:, 0, 0]) < 1e-9)


def test_prbs7_period():
    b = ng.prbs7(254)
    assert np.array_equal(b[:127], b[127:254])
    assert b[:127].sum() == 64


def test_pdn_numpy_single_cap_srf():
    spec = ng.PdnSpec(vrm_r=1e3, vrm_l=1.0, caps=[ng.Cap(c=100e-9, esr=0.01, esl=1e-9)])
    f0 = 1 / (2 * math.pi * math.sqrt(100e-9 * 1e-9))
    f = np.array([f0])
    assert abs(abs(ng.pdn_numpy(spec, f)[0]) - 0.01) < 1e-3


def test_analytic_via_formulas_sane():
    # dongu enduktansi aralik buyudukce artmali, oz enduktans pozitif
    assert fh.via_pair_loop_nh(1.6, 0.25, 2.0) > fh.via_pair_loop_nh(1.6, 0.25, 0.8) > 0
    assert 0.5 < fh.l_self_tube_nh(1.6, 0.25) < 1.5


# ---------------------------------------------------------------- FasterCap
@need("fastercap")
def test_fastercap_microstrip_matches_fd2d():
    from sipi.solvers import fastercap
    r = fastercap.solve("microstrip", 0.35, 0.035, 0.2, 4.3, budget_s=90)
    f = fd2d.solve(fd2d.microstrip_section(0.35, 0.2, 0.035, 4.3))
    assert abs(r.z0 - f.z0) / f.z0 < 0.04
    assert abs(r.eps_eff - f.eps_eff) / f.eps_eff < 0.04


@need("fastercap")
def test_fastercap_coupled_microstrip_next():
    from sipi.solvers import fastercap
    r = fastercap.solve("microstrip", 0.15, 0.035, 0.1, 4.1, s=0.12, budget_s=120)
    f = fd2d.solve(fd2d.microstrip_section(0.15, 0.1, 0.035, 4.1, s=0.12))
    assert abs(r.z_diff - f.z_diff) / f.z_diff < 0.05
    assert abs(r.next_coeff - f.next_coeff) / f.next_coeff < 0.08


@need("fastercap")
def test_fastercap3d_via_capacitance_range():
    from sipi.solvers import fastercap3d as f3
    r = f3.via_capacitance_pf(z_top=-0.0175, z_end=-0.379, d_drill=0.2, pad=0.45,
                              planes=[(-0.1525, 0.75), (-0.6055, 0.0)], er=4.25)
    j = f3.johnson_pad_pf(0.36, 0.45, 0.75, 4.25)
    assert 0.05 < r["c_via_gnd_pf"] < 0.5
    assert abs(r["c_via_gnd_pf"] - j) / j < 0.5


# ---------------------------------------------------------------- FastHenry
@need("fasthenry")
def test_fasthenry_via_pair_matches_grover():
    r = fh.via_pair_loop(1.6, 0.25, 1.0, f=(1e9, 1e9, 1))
    an = fh.via_pair_loop_nh(1.6, 0.25, 1.0)
    assert abs(r.at(1e9)[0] - an) / an < 0.08


@need("fasthenry")
def test_fasthenry_plane_spreading():
    zb = 0.0175; zp = 0.035 + 0.1 + 0.0175; zg = zp + 0.0175 + 0.7 + 0.0175
    r = fh.plane_path(size=(20.0, 20.0), z_pwr=zp, z_gnd=zg, cap_xy=(6, 10), cap_pitch=1.0,
                      ic_xy=(14, 10), via_d=0.3, z_top=zb, seg=24, f=(1e7, 1e7, 1))
    an = fh.plane_pair_spreading_nh(0.735, 8.0, 0.15, 0.15)
    assert abs(r.at(1e7)[0] - an) / an < 0.15


# ---------------------------------------------------------------- ngspice
@need("ngspice")
def test_ngspice_tdr_matches_numpy():
    el = [ng.Line.from_z0(52.4, 2.91, 0.02), ng.ViaPi(l=0.5e-9, c1=0.08e-12, c2=0.08e-12),
          ng.Line.from_z0(50.4, 4.2, 0.03)]
    r = ng.tdr_compare(el)
    assert r["max_abs_diff_ohm"] < 1.0
    assert r["rms_diff_ohm"] < 0.1


@need("ngspice")
def test_ngspice_cpl_crosstalk():
    f = fd2d.solve(fd2d.microstrip_section(0.15, 0.1, 0.035, 4.1, s=0.12))
    x = ng.crosstalk_compare(f.l, f.c, 0.03, rise=100e-12)
    assert abs(x["next_ngspice"] - x["next_numpy"]) / abs(x["next_numpy"]) < 0.03
    assert abs(x["next_ngspice"] - x["next_formula"]) / abs(x["next_formula"]) < 0.05
    assert abs(x["fext_ngspice"] - x["fext_numpy"]) / abs(x["fext_numpy"]) < 0.05


@need("ngspice")
def test_ngspice_eye_matches_numpy():
    el = [ng.Line.from_z0(50.0, 3.0, 0.03, r=10.0, g=2e-3)]
    e = ng.eye_compare(el, 3.2e9, n_bits=200)
    assert abs(e["ngspice"]["eye_height"] - e["numpy"]["eye_height"]) < 0.01


@need("ngspice")
def test_ngspice_pdn_matches_numpy():
    spec = ng.PdnSpec(plane_c=1e-9, caps=[ng.Cap(10e-6, 5e-3, 0.5e-9, 2, 0.5e-9),
                                          ng.Cap(100e-9, 0.02, 0.4e-9, 6, 0.5e-9)])
    r = ng.pdn_compare(spec, z_target=0.1)
    assert r["max_rel_diff"] < 1e-3


def test_emcheck_reports_missing_tools(monkeypatch, tmp_path, capsys):
    """Arac yoksa emcheck iz yigini yerine eksik araci yazip 2 doner."""
    from pathlib import Path
    from sipi import cli
    monkeypatch.setattr(extools, "find", lambda tool: None)
    ex = Path(__file__).resolve().parent.parent / "examples"
    rc = cli.main(["emcheck", str(ex / "demo_6L.sipi.json"), "--rules", str(ex / "rules.json"),
                   "--out", str(tmp_path / "o")])
    assert rc == 2
    assert "fasthenry" in capsys.readouterr().out
