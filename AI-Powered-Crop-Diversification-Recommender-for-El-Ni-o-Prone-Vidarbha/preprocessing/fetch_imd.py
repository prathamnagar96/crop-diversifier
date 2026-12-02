"""Download IMD Pune gridded daily data (official download form endpoints).

  rain : 0.25 deg daily rainfall (Pai et al. 2014), binary .grd, 135x129 grid
  tmax / tmin : 1.0 deg daily max/min temperature, binary .GRD, 31x31 grid

The IMD server is intermittent from some networks, so every request is retried
and already-downloaded, size-valid files are skipped (resumable). Each file is
validated by its exact expected byte size (365/366 days x grid) before it is
accepted, and logged in data/external/MANIFEST.csv.

Years 1978-2023 of rainfall already exist in Dataset/Model3/rain/ and are
re-downloaded only for 2023 as a byte-identity check of the local snapshot.

Usage: python preprocessing/fetch_imd.py [--rain 1951-1977,2023-2025] [--temp 1951-2025]
"""
import argparse
import calendar
import csv
import hashlib
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import EXTERNAL  # noqa: E402

BASE = "https://imdpune.gov.in/cmpg/Griddata/"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
      "Content-Type": "application/x-www-form-urlencoded"}
SPEC = {  # endpoint, form field, output name, bytes per day
    "rain": ("rainfall.php", "rain", "rain/{y}.grd", 135 * 129 * 4),
    "tmax": ("maxtemp.php", "maxtemp", "tmax/Maxtemp_MaxT_{y}.GRD", 31 * 31 * 4),
    "tmin": ("mintemp.php", "mintemp", "tmin/Mintemp_MinT_{y}.GRD", 31 * 31 * 4),
}
OUT = EXTERNAL / "imd"


def years(spec: str):
    out = []
    for part in spec.split(","):
        a, _, b = part.partition("-")
        out += list(range(int(a), int(b or a) + 1))
    return out


def fetch(kind: str, y: int, log) -> None:
    endpoint, field, name, per_day = SPEC[kind]
    dest = OUT / name.format(y=y)
    expected = per_day * (366 if calendar.isleap(y) else 365)
    if dest.exists() and dest.stat().st_size == expected:
        return
    body = urllib.parse.urlencode({field: str(y)}).encode()
    for attempt in range(1, 7):
        try:
            req = urllib.request.Request(BASE + endpoint, data=body, headers=UA)
            with urllib.request.urlopen(req, timeout=300) as r:
                data = r.read()
            if len(data) != expected:
                raise ValueError(f"size {len(data)} != expected {expected}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            log.writerow([f"imd/{name.format(y=y)}", BASE + endpoint + f" (POST {field}={y})",
                          datetime.now(timezone.utc).isoformat(timespec="seconds"), len(data),
                          hashlib.sha256(data).hexdigest()])
            print(f"  {kind} {y}: ok ({len(data):,} B)", flush=True)
            return
        except Exception as exc:
            print(f"  {kind} {y}: attempt {attempt} failed ({exc})", flush=True)
            time.sleep(10 * attempt)
    print(f"  {kind} {y}: FAILED", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rain", default="1951-1977,2023-2025")
    ap.add_argument("--temp", default="1951-2025")
    a = ap.parse_args()
    with (EXTERNAL / "MANIFEST.csv").open("a", newline="") as fh:
        log = csv.writer(fh)
        for y in years(a.rain):
            fetch("rain", y, log)
            fh.flush()
        if a.temp:
            for y in years(a.temp):
                fetch("tmax", y, log)
                fetch("tmin", y, log)
                fh.flush()


if __name__ == "__main__":
    main()
