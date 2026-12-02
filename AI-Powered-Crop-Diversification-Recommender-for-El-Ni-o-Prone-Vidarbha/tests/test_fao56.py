import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "preprocessing"))
from crop_params import CROP_LIST, CROPS  # noqa: E402
from et0 import extraterrestrial_radiation, penman_monteith  # noqa: E402
from fao56_sim import simulate  # noqa: E402


def _run(irrigation="none", seed=0):
    rng = np.random.default_rng(seed)
    T, R = 200, len(CROP_LIST)
    rain = rng.gamma(0.4, 20, size=(T, R)) * (rng.random((T, R)) < 0.5)
    et0 = rng.uniform(3, 8, size=(T, R))
    sim = simulate(rain, et0, sow_idx=np.full(R, 20), crops=CROP_LIST, theta_fc=np.full(R, 0.41),
                   theta_wp=np.full(R, 0.28), zr_cap=np.full(R, np.nan), cn=np.full(R, 89), irrigation=irrigation)
    return rain, sim


def test_mass_balance_closes():
    for irr in ("none", "protective", "assured"):
        rain, s = _run(irr)
        storage = s["TAW"] - s["Dr"]
        d_store = np.diff(storage, axis=0)
        flux = (rain - s["runoff"] - s["deep_perc"] - s["ETa"] + s["irrig"])[1:]
        assert np.abs(d_store - flux).max() < 1e-6, irr


def test_depletion_bounds_and_stress():
    _, s = _run()
    assert (s["Dr"] >= -1e-9).all() and (s["Dr"] <= s["TAW"] + 1e-9).all()
    assert (s["Ks"] >= 0).all() and (s["Ks"] <= 1).all()
    assert (s["ETa"] <= s["ETc"] + 1e-9).all()


def test_kc_resets_at_sowing():
    _, s = _run()
    for k, c in enumerate(CROP_LIST):
        assert np.isclose(s["kc"][20, k], CROPS[c]["kc"][0])


def test_assured_irrigation_reduces_stress():
    _, s0 = _run("none")
    _, s2 = _run("assured")
    assert s2["Ks"][25:].mean() >= s0["Ks"][25:].mean()


def test_et0_plausible_range():
    # FAO-56 Example 18 style check: hot dry day gives several mm, bounded
    v = penman_monteith(np.array([34.8]), np.array([25.6]), np.array([18.0]), np.array([22.07]),
                        np.array([2.0]), np.array([100.1]), np.array([13.73]), np.array([105]), 2.0)
    assert 3.0 < v[0] < 8.0
    assert extraterrestrial_radiation(np.array([-20.0]), np.array([246]))[0] > 30
