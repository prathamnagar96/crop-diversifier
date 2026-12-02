"""End-to-end demonstration: realistic farmer inputs -> four models -> optimiser -> plan.

Default case: the at-sowing plan (issue date 1 July 2026) for Kharif 2026, a strong El Nino
season. All models were trained on data up to 2025 at the latest, so this is a genuine
out-of-sample run. IMD 2026 gridded rainfall is not yet published, so June 2026 rainfall
comes from quantile-mapped NASA POWER (flagged in the output).
Usage: python inference/demo.py [district] [acres] [irrigation] [soil] [previous_crop] [sowing]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integration"))
from recommender import FarmerInput, format_text, recommend  # noqa: E402


def main():
    a = sys.argv[1:]
    f = FarmerInput(district=a[0] if a else "Akola", land_area=float(a[1]) if len(a) > 1 else 5.0,
                    irrigation=a[2] if len(a) > 2 else "none", soil_type=a[3] if len(a) > 3 else "deep_black",
                    previous_crop=a[4] if len(a) > 4 else "soybean", sowing_period=a[5] if len(a) > 5 else "normal",
                    ph=7.8, n_kg_ha=210, p_kg_ha=32, k_kg_ha=410, season_year=2026)
    r = recommend(f)
    print(format_text(r))
    out = ROOT / "reports" / "examples"
    out.mkdir(parents=True, exist_ok=True)
    name = f"recommendation_{f.district}_{f.irrigation}_{f.season_year}.json"
    (out / name).write_text(json.dumps(r, indent=2, default=float))
    print(f"\n[saved reports/examples/{name}]")


if __name__ == "__main__":
    main()
