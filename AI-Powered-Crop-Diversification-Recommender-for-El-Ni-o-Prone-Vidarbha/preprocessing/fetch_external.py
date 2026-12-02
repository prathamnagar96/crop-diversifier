"""Download small, authoritative external datasets into data/external/.

Every file is recorded in data/external/MANIFEST.csv with its source URL,
retrieval time (UTC), size and SHA-256, so the exact vintage used by the
models is reproducible. Re-running overwrites files and appends to the manifest.

Large sources (IMD 1901-2025 rainfall grids, NASA POWER for 11 districts,
SoilGrids, ESA CCI soil moisture) are fetched by dedicated scripts in the
data-pipeline phase; see reports/PROJECT_ARCHITECTURE.md, section P.

Usage:  python preprocessing/fetch_external.py [--only noaa,dld,...]
"""
import argparse
import csv
import hashlib
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import EXTERNAL  # noqa: E402

UA = {"User-Agent": "Mozilla/5.0 (PBL5 research data pipeline)"}
DLD = "http://data.icrisat.org/dldAPI/apportioned/"

SOURCES = {
    "noaa": [
        ("noaa_cpc/oni.ascii.txt", "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt"),
        ("noaa_cpc/ersst5.nino.mth.91-20.ascii", "https://www.cpc.ncep.noaa.gov/data/indices/ersst5.nino.mth.91-20.ascii"),
        ("noaa_psl/dmi.had.long.data", "https://psl.noaa.gov/gcos_wgsp/Timeseries/Data/dmi.had.long.data"),
        ("noaa_psl/omi.1x.txt", "https://psl.noaa.gov/mjo/mjoindex/omi.1x.txt"),
    ],
    "dld": [
        ("icrisat_dld/districts.json", DLD + "districts"),
        ("icrisat_dld/area-production-yield.json", DLD + "area-production-yield"),
        ("icrisat_dld/cropwise-irrigated-area.json", DLD + "cropwise-irrigated-area"),
        ("icrisat_dld/sourcewise-irrigated-area.json", DLD + "sourcewise-irrigated-area"),
        ("icrisat_dld/farm-harvest-prices.json", DLD + "farm-harvest-prices"),
        # Unapportioned = present-day districts (all 11 Vidarbha districts), 1990 onwards
        ("icrisat_dld/unapportioned/area-production-yield.json",
         DLD.replace("apportioned/", "unapportioned/") + "area-production-yield"),
    ],
    "boundaries": [
        ("geoboundaries/IND_ADM2_meta.json", "https://www.geoboundaries.org/api/current/gbOpen/IND/ADM2/"),
        ("geoboundaries/geoBoundaries-IND-ADM2_simplified.geojson",
         "https://github.com/wmgeolab/geoBoundaries/raw/9469f09/releaseData/gbOpen/IND/ADM2/"
         "geoBoundaries-IND-ADM2_simplified.geojson"),
    ],
}


def fetch(url: str, dest: Path, retries: int = 3) -> bytes:
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                data = r.read()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            return data
        except Exception as exc:  # network errors are reported, not fatal
            print(f"  attempt {attempt} failed: {exc}")
            time.sleep(3 * attempt)
    raise RuntimeError(f"could not fetch {url}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=",".join(SOURCES), help="comma-separated source groups")
    groups = ap.parse_args().only.split(",")

    manifest = EXTERNAL / "MANIFEST.csv"
    new = not manifest.exists()
    with manifest.open("a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["path", "url", "retrieved_utc", "bytes", "sha256"])
        for g in groups:
            for rel, url in SOURCES[g]:
                print(f"[{g}] {url}")
                try:
                    data = fetch(url, EXTERNAL / rel)
                except RuntimeError as exc:
                    print(f"  SKIPPED: {exc}")
                    continue
                w.writerow([rel, url, datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            len(data), hashlib.sha256(data).hexdigest()])
                print(f"  -> {rel} ({len(data):,} bytes)")


if __name__ == "__main__":
    main()
