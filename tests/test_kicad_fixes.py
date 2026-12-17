"""KiCad karsilastirmasindan gelen duzeltmeler: lehim maskesi, tek mod gecikmesi, gomulu cift Zdiff."""
import pytest

from sipi.solvers import analytic, fd2d


def test_soldermask_lowers_z0_a_few_percent():
    bare = fd2d.solve(fd2d.microstrip_section(0.17, 0.1, 0.035, 4.1), refine=8)
    mask = fd2d.solve(fd2d.microstrip_section(0.17, 0.1, 0.035, 4.1, sm_t=0.01, sm_er=3.5), refine=8)
    drop = (bare.z0 - mask.z0) / bare.z0 * 100
    assert 1.5 < drop < 4.5
    assert mask.eps_eff > bare.eps_eff


def test_odd_mode_eps_below_single_line_on_microstrip_pair():
    r = fd2d.solve(fd2d.microstrip_section(0.15, 0.1, 0.035, 4.1, s=0.12), refine=8)
    single = fd2d.solve(fd2d.microstrip_section(0.15, 0.1, 0.035, 4.1), refine=8)
    assert r.eps_odd < single.eps_eff < r.eps_even


@pytest.mark.parametrize("w,s,h1,h2,t", [(0.12, 0.20, 0.2, 0.2, 0.018), (0.10, 0.10, 0.15, 0.25, 0.035),
                                         (0.20, 0.15, 0.2, 0.2, 0.035)])
def test_stripline_pair_analytic_close_to_fd2d(w, s, h1, h2, t):
    zd, ze = analytic.stripline_coupled_zdiff(w, s, h1, h2, t, 4.25)
    r = fd2d.solve(fd2d.stripline_section(w, h1, h2, t, 4.25, 4.25, s=s), refine=8)
    assert zd == pytest.approx(r.z_diff, rel=0.03)
    assert ze == pytest.approx(r.z_even, rel=0.03)


def test_pair_delay_uses_odd_mode(tmp_path):
    from tests.test_pipeline import _demo
    from sipi.controller import analyze
    board, rules = _demo(tmp_path)
    res = analyze(board, rules, tmp_path / "out", solver="fd2d", log=lambda *a: None)
    pair = res["diff_pairs"][0]
    assert pair["eps_odd"] < 3.0 and "delay_ps" in pair
    legs = {n["net"]: n for n in res["nets"] if n["net"] in (pair["pos"], pair["neg"])}
    for n in legs.values():
        assert n["delay_ps"] == pair["delay_ps"]
