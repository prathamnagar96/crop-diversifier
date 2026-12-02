"""Tidy climate-index tables with an explicit `available_from` date per value.

Leakage control: any model that uses an index value at issue date t may only
use rows with available_from <= t. Publication lags are conservative:
  Nino-3.4 monthly (CPC ERSSTv5)  : value for month m available on day 10 of month m+1
  ONI 3-month season ending in m  : day 10 of month m+1
  DMI monthly (PSL HadISST)       : day 1 of month m+2  (PSL updates with ~1-2 month lag)
  MJO OMI daily (PSL)             : day d+2
Outputs: data/processed/indices_monthly.parquet, omi_daily.parquet
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import EXTERNAL, PROCESSED  # noqa: E402

SEAS_END = {"DJF": 2, "JFM": 3, "FMA": 4, "MAM": 5, "AMJ": 6, "MJJ": 7, "JJA": 8,
            "JAS": 9, "ASO": 10, "SON": 11, "OND": 12, "NDJ": 1}


def month_start(y, m):
    return pd.to_datetime(pd.DataFrame({"year": y, "month": m, "day": 1}))


def main():
    n34 = pd.read_csv(EXTERNAL / "noaa_cpc/ersst5.nino.mth.91-20.ascii", sep=r"\s+")
    n34 = n34.rename(columns={"YR": "year", "MON": "month", "ANOM.3": "nino34_anom"})[["year", "month", "nino34_anom"]]
    n34["available_from"] = month_start(n34.year, n34.month) + pd.DateOffset(months=1, days=9)

    oni = pd.read_csv(EXTERNAL / "noaa_cpc/oni.ascii.txt", sep=r"\s+").rename(columns={"YR": "year", "ANOM": "oni"})
    oni["month"] = oni.SEAS.map(SEAS_END)
    oni.loc[oni.SEAS == "NDJ", "year"] += 1          # NDJ of year Y ends in Jan of Y+1
    oni["available_from"] = month_start(oni.year, oni.month) + pd.DateOffset(months=1, days=9)
    oni = oni[["year", "month", "SEAS", "oni", "available_from"]]

    rows = []
    for line in (EXTERNAL / "noaa_psl/dmi.had.long.data").read_text().splitlines()[1:]:
        p = line.split()
        if len(p) == 13 and p[0].isdigit():
            rows += [(int(p[0]), i + 1, float(v)) for i, v in enumerate(p[1:]) if float(v) > -99]
    dmi = pd.DataFrame(rows, columns=["year", "month", "dmi"])
    dmi["available_from"] = month_start(dmi.year, dmi.month) + pd.DateOffset(months=2)

    m = n34.merge(dmi[["year", "month", "dmi"]], on=["year", "month"], how="outer")
    m = m.merge(oni[["year", "month", "oni"]], on=["year", "month"], how="left").sort_values(["year", "month"])
    m.to_parquet(PROCESSED / "indices_monthly.parquet", index=False)
    n34.to_parquet(PROCESSED / "nino34_monthly.parquet", index=False)
    oni.to_parquet(PROCESSED / "oni_seasonal.parquet", index=False)
    dmi.to_parquet(PROCESSED / "dmi_monthly.parquet", index=False)

    # omi.1x.txt columns: year month day PC1 PC2 amplitude (starts 1991-01-01).
    # The angle is kept as a continuous feature; no phase numbering convention is asserted.
    omi = pd.read_csv(EXTERNAL / "noaa_psl/omi.1x.txt", sep=r"\s+", header=None,
                      names=["year", "month", "day", "pc1", "pc2", "amp"])
    omi["date"] = pd.to_datetime(omi[["year", "month", "day"]])
    ang = np.arctan2(-omi.pc1, omi.pc2)
    omi["omi_sin"], omi["omi_cos"] = np.sin(ang), np.cos(ang)
    omi["available_from"] = omi.date + pd.Timedelta(days=2)
    omi[["date", "pc1", "pc2", "amp", "omi_sin", "omi_cos", "available_from"]].to_parquet(
        PROCESSED / "omi_daily.parquet", index=False)
    print(f"nino34 {n34.year.min()}-{n34.year.max()}, oni {oni.year.min()}-{oni.year.max()}, "
          f"dmi {dmi.year.min()}-{dmi.year.max()}, omi {omi.date.min().date()}..{omi.date.max().date()}")


if __name__ == "__main__":
    main()
