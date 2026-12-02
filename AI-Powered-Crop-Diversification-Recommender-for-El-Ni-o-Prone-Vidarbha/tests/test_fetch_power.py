import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "preprocessing"))
from fetch_power import append_power_rows, initial_power_file, local_end  # noqa: E402


HEADER = b"""-BEGIN HEADER-
NASA POWER
-END HEADER-
YEAR,DOY,T2M_MAX,PRECTOTCORR
"""


def test_missing_power_rows_are_excluded_and_retried(tmp_path):
    dest = tmp_path / "weather.csv"
    first = HEADER + b"2026,260,30,1.5\n2026,261,-999,-999\n"
    dest.write_bytes(initial_power_file(first))

    assert local_end(dest).isoformat() == "2026-09-17"
    assert b"2026,261" not in dest.read_bytes()

    append_power_rows(dest, HEADER + b"2026,261,31,2.0\n2026,262,-999,-999\n")

    assert local_end(dest).isoformat() == "2026-09-18"
    rows = list(csv.DictReader(dest.read_text().splitlines()[3:]))
    assert [row["DOY"] for row in rows] == ["260", "261"]
