"""District polygons and polygon-weighted aggregation of gridded data.

A district value is the area-weighted mean over every grid cell that
intersects the district polygon (weight = fraction of the cell's area inside
the polygon), renormalised over cells that are valid on that day. No district
is ever represented by a single nearest cell.
"""
import calendar
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from shapely.geometry import box, shape

from config import (EXTERNAL, GEOB_FILE, GEOB_NAME, IMD_LAT0, IMD_LON0, IMD_MISSING, IMD_NX, IMD_NY,
                    IMD_RAIN_DIR, IMD_RES, VIDARBHA_DISTRICTS)

# IMD 1.0 deg temperature grid: 31 x 31, lon 67.5-97.5, lat 7.5-37.5, missing 99.9
T_NX = T_NY = 31
T_LON0, T_LAT0, T_RES = 67.5, 7.5, 1.0
T_MISSING = 99.9


@lru_cache(maxsize=1)
def district_polygons() -> dict:
    g = json.loads(Path(GEOB_FILE).read_text(encoding="utf-8"))
    by_name = {f["properties"]["shapeName"]: shape(f["geometry"]) for f in g["features"]}
    return {d: by_name[GEOB_NAME[d]] for d in VIDARBHA_DISTRICTS}


def cell_weights(lon0: float, lat0: float, res: float, nx: int, ny: int) -> np.ndarray:
    """Return W[district, ny*nx]: fraction of each cell's area inside each district."""
    polys = district_polygons()
    W = np.zeros((len(polys), ny * nx))
    for k, (_, poly) in enumerate(polys.items()):
        x0, y0, x1, y1 = poly.bounds
        j0, j1 = int(np.floor((x0 - lon0) / res - 0.5)), int(np.ceil((x1 - lon0) / res + 0.5))
        i0, i1 = int(np.floor((y0 - lat0) / res - 0.5)), int(np.ceil((y1 - lat0) / res + 0.5))
        for i in range(max(i0, 0), min(i1, ny - 1) + 1):
            for j in range(max(j0, 0), min(j1, nx - 1) + 1):
                cx, cy = lon0 + res * j, lat0 + res * i
                cell = box(cx - res / 2, cy - res / 2, cx + res / 2, cy + res / 2)
                a = cell.intersection(poly).area
                if a > 0:
                    W[k, i * nx + j] = a / cell.area
    return W


def imd_rain_files() -> dict:
    """year -> path. Official re-downloads in data/external/imd/rain take priority."""
    files = {int(p.stem): p for p in Path(IMD_RAIN_DIR).glob("*.grd")}
    files.update({int(p.stem): p for p in (EXTERNAL / "imd" / "rain").glob("*.grd")})
    return dict(sorted(files.items()))


def read_imd_rain(path: Path, year: int) -> np.ndarray:
    nd = 366 if calendar.isleap(year) else 365
    a = np.fromfile(path, dtype="<f4").reshape(nd, IMD_NY * IMD_NX).astype(np.float64)
    a[a <= IMD_MISSING + 1] = np.nan
    return a


def imd_temp_files(kind: str) -> dict:
    pat = {"tmax": "Maxtemp_MaxT_*.GRD", "tmin": "Mintemp_MinT_*.GRD"}[kind]
    return {int(p.stem.split("_")[-1]): p for p in sorted((EXTERNAL / "imd" / kind).glob(pat))}


def read_imd_temp(path: Path, year: int) -> np.ndarray:
    nd = 366 if calendar.isleap(year) else 365
    a = np.fromfile(path, dtype="<f4").reshape(nd, T_NY * T_NX).astype(np.float64)
    a[(a >= T_MISSING - 0.01) | (a < -50)] = np.nan
    return a


def weighted_mean(A: np.ndarray, W: np.ndarray) -> np.ndarray:
    """A[days, cells] (NaN = missing), W[districts, cells] -> [days, districts]."""
    valid = ~np.isnan(A)
    num = np.nan_to_num(A) @ W.T
    den = valid.astype(float) @ W.T
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(den > 0, num / den, np.nan)


def imd_rain_weights() -> np.ndarray:
    return cell_weights(IMD_LON0, IMD_LAT0, IMD_RES, IMD_NX, IMD_NY)


def imd_temp_weights() -> np.ndarray:
    return cell_weights(T_LON0, T_LAT0, T_RES, T_NX, T_NY)
