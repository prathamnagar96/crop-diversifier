"""Download NASA POWER daily data for every MERRA-2 grid centre inside each
Vidarbha district polygon (geoBoundaries ADM2). District values are later the
mean over these points (preprocessing/build_weather.py), not a single point.

MERRA-2 meteorology grid: 0.5 deg lat x 0.625 deg lon, centres at
lat = -90 + 0.5 i, lon = -180 + 0.625 j. A district with no interior centre
falls back to its polygon's representative point.

Usage: python preprocessing/fetch_power.py [--start 19810101] [--end YYYYMMDD]
"""
import argparse
import csv
import hashlib
import json
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from shapely.geometry import Point, shape

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import EXTERNAL, GEOB_FILE, GEOB_NAME, VIDARBHA_DISTRICTS  # noqa: E402

PARAMS = ["T2M_MAX", "T2M_MIN", "T2M", "T2MDEW", "RH2M", "WS2M", "PS", "ALLSKY_SFC_SW_DWN",
          "CLRSKY_SFC_SW_DWN", "PRECTOTCORR", "GWETROOT", "GWETTOP", "GWETPROF"]
API = ("https://power.larc.nasa.gov/api/temporal/daily/point?parameters={p}&community=AG"
       "&longitude={lon}&latitude={lat}&start={s}&end={e}&format=CSV&time-standard=LST")
OUT = EXTERNAL / "nasa_power"


def district_polygons():
    g = json.loads(GEOB_FILE.read_text(encoding="utf-8"))
    by_name = {f["properties"]["shapeName"]: shape(f["geometry"]) for f in g["features"]}
    return {d: by_name[GEOB_NAME[d]] for d in VIDARBHA_DISTRICTS}


def merra_points(poly):
    x0, y0, x1, y1 = poly.bounds
    lats = np.arange(np.floor(y0 * 2) / 2, y1 + 0.5, 0.5)
    lons = -180 + 0.625 * np.arange(np.floor((x0 + 180) / 0.625), np.ceil((x1 + 180) / 0.625) + 1)
    pts = [(round(la, 3), round(lo, 4)) for la in lats for lo in lons if poly.contains(Point(lo, la))]
    if not pts:
        rp = poly.representative_point()
        pts = [(round(rp.y, 3), round(rp.x, 4))]
    return pts


def local_end(dest):
    if not dest.exists():
        return None
    with dest.open("rb") as fh:
        rows = valid_power_rows(fh.read())
    dates = [datetime.strptime(f"{row[0]}-{row[1]}", "%Y-%j").date() for row in rows]
    return max(dates) if dates else None


def valid_power_rows(payload):
    lines = payload.decode("utf-8").splitlines()
    marker = lines.index("-END HEADER-")
    header = next(csv.reader([lines[marker + 1]]))
    rain_index = header.index("PRECTOTCORR")
    rows = []
    for row in csv.reader(lines[marker + 2:]):
        if len(row) <= rain_index or len(row) < 2:
            continue
        try:
            year, day_of_year = int(row[0]), int(row[1])
            rainfall = float(row[rain_index])
            datetime.strptime(f"{year}-{day_of_year}", "%Y-%j")
        except ValueError:
            continue
        if rainfall >= 0:
            rows.append(row)
    return rows


def append_power_rows(dest, payload):
    rows = valid_power_rows(payload)
    if not rows:
        return
    with dest.open("ab") as fh:
        fh.write(b"\n")
        fh.write("\n".join(",".join(row) for row in rows).encode("utf-8"))
        fh.write(b"\n")


def initial_power_file(payload):
    lines = payload.decode("utf-8").splitlines()
    marker = lines.index("-END HEADER-")
    rows = valid_power_rows(payload)
    return ("\n".join(lines[:marker + 2] + [",".join(row) for row in rows]) + "\n").encode("utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="19810101")
    ap.add_argument("--end", default=datetime.now(timezone.utc).strftime("%Y%m%d"))
    a = ap.parse_args()
    if a.end.upper() == "YYYYMMDD":
        ap.error("--end must be an eight-digit date, for example 20261017")
    OUT.mkdir(parents=True, exist_ok=True)
    points = []
    failed = []
    with (EXTERNAL / "MANIFEST.csv").open("a", newline="") as fh:
        log = csv.writer(fh)
        for d, poly in district_polygons().items():
            for lat, lon in merra_points(poly):
                points.append({"district": d, "lat": lat, "lon": lon})
                dest = OUT / f"{d}_{lat}_{lon}.csv"
                existing_end = local_end(dest)
                requested_end = datetime.strptime(a.end, "%Y%m%d").date()
                if existing_end and existing_end >= requested_end:
                    continue
                fetch_start = max(
                    datetime.strptime(a.start, "%Y%m%d").date(),
                    (existing_end + timedelta(days=1)) if existing_end else datetime.strptime(a.start, "%Y%m%d").date(),
                )
                url = API.format(p=",".join(PARAMS), lat=lat, lon=lon,
                                 s=fetch_start.strftime("%Y%m%d"), e=a.end)
                for attempt in range(1, 5):
                    try:
                        with urllib.request.urlopen(url, timeout=600) as r:
                            data = r.read()
                        break
                    except Exception as exc:
                        print(f"  {d} {lat},{lon} attempt {attempt}: {exc}", flush=True)
                        time.sleep(15 * attempt)
                else:
                    failed.append(f"{d} {lat},{lon}")
                    print(f"  {d} {lat},{lon}: FAILED", flush=True)
                    continue
                if existing_end:
                    append_power_rows(dest, data)
                else:
                    cleaned = initial_power_file(data)
                    if not valid_power_rows(data):
                        failed.append(f"{d} {lat},{lon} (no valid rainfall rows)")
                        print(f"  {d} {lat},{lon}: no valid rainfall rows", flush=True)
                        continue
                    dest.write_bytes(cleaned)
                log.writerow([f"nasa_power/{dest.name}", url, datetime.now(timezone.utc).isoformat(timespec="seconds"),
                              len(data), hashlib.sha256(data).hexdigest()])
                fh.flush()
                print(f"  {d} {lat},{lon}: {len(data):,} B", flush=True)
    (OUT / "points.json").write_text(json.dumps(points, indent=1))
    if failed:
        raise RuntimeError(f"NASA POWER fetch failed for {len(failed)} point(s): {', '.join(failed)}")


if __name__ == "__main__":
    main()
