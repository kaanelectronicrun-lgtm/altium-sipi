import math

import pytest

from sipi.solvers import analytic, fd2d


@pytest.mark.parametrize("w,h,t,er", [(0.35, 0.2, 0.035, 4.3), (0.2, 0.1, 0.018, 3.7), (1.0, 0.5, 0.005, 4.0)])
def test_microstrip_fd2d_matches_hammerstad(w, h, t, er):
    z_hj, ee_hj = analytic.microstrip(w, h, t, er)
    r = fd2d.solve(fd2d.microstrip_section(w, h, t, er))
    assert abs(r.z0 - z_hj) / z_hj < 0.03
    assert abs(r.eps_eff - ee_hj) / ee_hj < 0.03


def test_stripline_fd2d_matches_cohn_thin():
    # Cohn: ince iz icin tam cozum
    w, b, er = 0.15, 0.4, 4.0
    z_cohn = analytic.stripline_symmetric(w, b, 0.0, er)
    t = 0.001
    r = fd2d.solve(fd2d.stripline_section(w, (b - t) / 2, (b - t) / 2, t, er, er))
    assert abs(r.z0 - z_cohn) / z_cohn < 0.02
    assert abs(r.eps_eff - er) < 1e-6


def test_stripline_has_no_fext_and_positive_next():
    r = fd2d.solve(fd2d.stripline_section(0.1, 0.1, 0.1, 0.018, 4.0, 4.0, s=0.15))
    assert abs(r.fext_factor) < 1e-3
    assert 0 < r.next_coeff < 0.25
    assert r.z_odd < r.z0 < r.z_even


def test_microstrip_diff_pair_reasonable():
    r = fd2d.solve(fd2d.microstrip_section(0.15, 0.1, 0.035, 4.1, s=0.12))
    assert 80 < r.z_diff < 100
    assert r.fext_factor < 0  # microstrip'te FEXT negatif


def test_lossless_line_s21_phase():
    from sipi.solvers import channel
    f = channel.frequency(10, 101)
    seg = channel.LineSegment(z0=50, eps_eff=4.0, er=4.0, tan_d=0.0, width_mm=1e6, length_mm=30)
    n = channel.line_network(seg, f)
    import numpy as np
    assert np.max(np.abs(n.s[:, 0, 0])) < 1e-6        # eslesmis hat: yansima yok
    beta_l = 2 * math.pi * f.f[-1] * 2.0 / 299792458.0 * 0.03
    assert abs(np.angle(n.s[-1, 1, 0]) - (-beta_l + 2 * math.pi * round(beta_l / (2 * math.pi)))) < 1e-3
