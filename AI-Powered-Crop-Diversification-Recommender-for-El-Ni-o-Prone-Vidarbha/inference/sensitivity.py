"""Show that allocations come from the optimiser and respond to farmer inputs.
Writes reports/examples/sensitivity_2026.csv. Usage: python inference/sensitivity.py"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integration"))
from recommender import FarmerInput, recommend  # noqa: E402

BASE = dict(district="Akola", land_area=5, soil_type="deep_black", previous_crop="soybean", season_year=2026)
CASES = [
    ("Akola baseline (rainfed, balanced)", {}),
    ("risk: cautious", {"risk_preference": "cautious"}),
    ("risk: return-seeking", {"risk_preference": "return_seeking"}),
    ("irrigation: protective", {"irrigation": "protective"}),
    ("soil: shallow", {"soil_type": "shallow"}),
    ("sowing: late", {"sowing_period": "late"}),
    ("previous crop: cotton", {"previous_crop": "cotton"}),
    ("Gondia (eastern paddy belt)", {"district": "Gondia", "soil_type": "unknown", "previous_crop": "rice"}),
    ("Yavatmal, 1 acre, medium black", {"district": "Yavatmal", "land_area": 1, "soil_type": "medium_black",
                                        "previous_crop": "cotton"}),
    ("Nagpur, red soil", {"district": "Nagpur", "soil_type": "red_lateritic", "previous_crop": None}),
]


def main():
    rows = []
    for name, change in CASES:
        r = recommend(FarmerInput(**{**BASE, **change}))
        p = r["recommended_plan"]
        rows.append({"case": name, "plan": ", ".join(f"{a['crop']} {a['share']*100:.0f}%" for a in p["allocation"]),
                     "expected_net_k_rs_ha": round(p["expected_net_return_k_rs_ha"], 1),
                     "worst20_net_k_rs_ha": round(p["worst20pct_net_return_k_rs_ha"], 1),
                     "best_single_crop": r["best_single_crop"]["allocation"][0]["crop"],
                     "diversification_gain_worst20": round(r["diversification_benefit_k_rs_ha"], 1),
                     "monsoon_risk": r["climate_risk"]["class"], "p_deficient": round(r["climate_risk"]["p_deficient_monsoon"], 2),
                     "dry_spell_risk": r["dry_spell_risk"]["class"],
                     "p7": round(r["dry_spell_risk"]["p_ge7_consecutive_dry_days_next14"], 2),
                     "soil_water": r["soil_water"]["class"], "overall_stress": r["overall_climate_stress"]["class"]})
    df = pd.DataFrame(rows)
    out = ROOT / "reports/examples/sensitivity_2026.csv"
    df.to_csv(out, index=False)
    pd.set_option("display.width", 250)
    print(df.to_string(index=False))


if __name__ == "__main__":
    main()
