"""Operational data access for inference.

IMD final gridded rainfall is published with ~1 year delay (latest here: 2025).
For dates after the last IMD day, district rainfall is taken from NASA POWER
PRECTOTCORR (MERRA-2 based) after EMPIRICAL QUANTILE MAPPING onto the IMD
distribution, fitted per district x calendar month on the overlap 1981-last IMD year.
Rows filled this way are flagged source='power_qm'. This is a documented
approximation: MERRA-2 precipitation is a reanalysis product, not a gauge analysis.
"""
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "preprocessing"))
from config import PROCESSED  # noqa: E402

Q = np.linspace(0, 1, 201)


@lru_cache(maxsize=1)
def _tables():
    r = pd.read_parquet(PROCESSED / "rain_daily.parquet")
    w = pd.read_parquet(PROCESSED / "weather_daily.parquet")
    return r, w


@lru_cache(maxsize=1)
def quantile_maps():
    r, w = _tables()
    m = w[["date", "district", "prec_power"]].merge(r, on=["date", "district"])
    m = m[m.date.dt.year >= 1981].dropna()
    maps = {}
    for (d, mon), g in m.groupby([m.district, m.date.dt.month]):
        maps[(d, mon)] = (np.quantile(g.prec_power, Q), np.quantile(g.rain_mm, Q))
    return maps


def map_power_to_imd(district, dates, prec):
    maps = quantile_maps()
    out = np.empty(len(prec))
    for i, (dt, p) in enumerate(zip(dates, prec)):
        qp, qi = maps[(district, dt.month)]
        out[i] = np.interp(p, qp, qi)
    return out


@lru_cache(maxsize=4)
def extended_rain(until: str) -> pd.DataFrame:
    """IMD rainfall, extended to `until` with quantile-mapped POWER where IMD is unavailable."""
    r, w = _tables()
    last_imd = r.date.max()
    r = r.assign(source="imd")
    ext = w[(w.date > last_imd) & (w.date <= pd.Timestamp(until))][["date", "district", "prec_power"]]
    parts = [r]
    for d, g in ext.groupby("district"):
        parts.append(pd.DataFrame({"date": g.date.values, "district": d,
                                   "rain_mm": map_power_to_imd(d, g.date, g.prec_power.values), "source": "power_qm"}))
    return pd.concat(parts, ignore_index=True).sort_values(["district", "date"]).reset_index(drop=True)


def weather():
    return _tables()[1]


def qm_skill(fit_years=(1981, 2010), eval_years=(2011, 2025)):
    """Held-out diagnostic: maps fitted on fit_years, evaluated on JJAS of eval_years."""
    r, w = _tables()
    m = w[["date", "district", "prec_power"]].merge(r, on=["date", "district"]).dropna()
    fit = m[m.date.dt.year.between(*fit_years)]
    maps = {k: (np.quantile(g.prec_power, Q), np.quantile(g.rain_mm, Q))
            for k, g in fit.groupby([fit.district, fit.date.dt.month])}
    ev = m[m.date.dt.year.between(*eval_years) & m.date.dt.month.between(6, 9)]
    res = []
    for d, g in ev.groupby("district"):
        g = g.copy()
        g["qm"] = [np.interp(p, *maps[(d, dt.month)]) for dt, p in zip(g.date, g.prec_power)]
        mo = g.groupby([g.date.dt.year, g.date.dt.month])[["rain_mm", "qm"]].sum()
        dry_i, dry_q = (g.rain_mm < 2.5).mean(), (g.qm < 2.5).mean()
        res.append({"district": d, "monthly_corr": mo.corr().iloc[0, 1], "daily_corr": g[["rain_mm", "qm"]].corr().iloc[0, 1],
                    "dry_day_frac_imd": dry_i, "dry_day_frac_qm": dry_q})
    return pd.DataFrame(res)
