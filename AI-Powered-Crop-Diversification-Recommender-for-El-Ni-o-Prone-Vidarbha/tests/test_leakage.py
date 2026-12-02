"""Automated leakage checks (architecture document, section K)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in ("preprocessing", "training", "inference"):
    sys.path.insert(0, str(ROOT / p))
PROC = ROOT / "data" / "processed"


def test_m3_target_window_is_strictly_future():
    import train_model_03 as t3
    dry = np.array([0, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0], bool)
    mr = t3.future_max_run(dry, h=14)
    # at t=0 the window is days 1..14: 7 consecutive dry days (1..7)
    assert mr[0] == 7
    # at t=1 the window is days 2..15: day 1 (dry, in the past) must NOT count -> 6
    assert mr[1] == 6
    # changing day t itself must not change the target at t
    dry2 = dry.copy()
    dry2[0] = True
    assert t3.future_max_run(dry2, h=14)[0] == mr[0]


def test_m3_features_do_not_change_when_future_rain_changes():
    import train_model_03 as t3
    r = pd.read_parquet(PROC / "rain_daily.parquet")
    r = r[r.date.dt.year.between(2014, 2016)]
    t = pd.Timestamp("2015-07-15")
    base = t3.build_dataset(r=r, inference=True)
    r2 = r.copy()
    r2.loc[r2.date > t, "rain_mm"] = 500.0            # perturb the future only
    pert = t3.build_dataset(r=r2, inference=True)
    cols = [c for c in t3.FEATURES if c not in ("clim_prob", "season_cum_anom", "rain_7_anom", "region_rain_7")]
    a = base[base.date == t].sort_values("district")[cols].reset_index(drop=True)
    b = pert[pert.date == t].sort_values("district")[cols].reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b)
    ra = base[base.date == t].region_rain_7.values
    rb = pert[pert.date == t].region_rain_7.values
    assert np.allclose(ra, rb)


def test_m3_no_nov_to_jun_join():
    import train_model_03 as t3
    df = pd.read_parquet(PROC / "m3_dataset.parquet")
    jun1 = df[(df.date.dt.month == 6) & (df.date.dt.day == 1)]
    r = pd.read_parquet(PROC / "rain_daily.parquet").set_index(["district", "date"]).rain_mm
    for _, row in jun1.head(20).iterrows():
        prev7 = r.loc[row.district].loc[row.date - pd.Timedelta(days=6):row.date].sum()
        assert np.isclose(prev7, row.rain_sum_7)      # window = 26 May .. 1 June of the SAME year


def test_indices_respect_publication_lag():
    import train_model_02 as t2
    d = t2.build_dataset("jun1")
    # on 1 June the May Nino-3.4 value (published ~10 June) must be missing
    assert d.nino34_m5.isna().all() and d.nino34_m6.isna().all()
    assert d.nino34_m4.notna().any()


def test_crop_target_uses_only_prior_years():
    import build_crop_panel as bcp
    years = np.arange(2000, 2012)
    logy = np.log(np.linspace(500, 900, 12))
    base = bcp.causal_trend(years, logy)
    logy2 = logy.copy()
    logy2[-1] += 5                                   # shock the final year
    shocked = bcp.causal_trend(years, logy2)
    assert np.allclose(base, shocked, equal_nan=True)   # the trend at Y never sees Y
