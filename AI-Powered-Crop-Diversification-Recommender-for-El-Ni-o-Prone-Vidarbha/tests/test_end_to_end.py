"""End-to-end: realistic farmer input -> recommendation from the optimiser."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integration"))
from recommender import MAX_SHARE, MIN_SHARE, FarmerInput, recommend  # noqa: E402


@pytest.fixture(scope="module")
def result():
    return recommend(FarmerInput(district="Akola", land_area=5, irrigation="none", soil_type="deep_black",
                                 previous_crop="soybean", sowing_period="normal", ph=7.8, n_kg_ha=210,
                                 p_kg_ha=32, k_kg_ha=410, season_year=2026))


def test_allocation_is_valid(result):
    alloc = result["recommended_plan"]["allocation"]
    shares = np.array([a["share"] for a in alloc])
    assert np.isclose(shares.sum(), 1.0)
    assert 1 <= len(alloc) <= result["max_crops"]
    if len(alloc) > 1:
        assert (shares >= MIN_SHARE - 0.05 - 1e-9).all() and (shares <= MAX_SHARE + 0.05 + 1e-9).all()
    assert np.isclose(sum(a["area"] for a in alloc), 5.0)
    for a in alloc:
        assert result["crop_suitability"][a["crop"]]["feasible"]


def test_rotation_cap_respected(result):
    soy = [a for a in result["recommended_plan"]["allocation"] if a["crop"] == "soybean"]
    if soy and len(result["recommended_plan"]["allocation"]) > 1:
        assert soy[0]["share"] <= 0.4 + 0.05 + 1e-9


def test_risk_outputs_are_probabilities(result):
    for v in (result["climate_risk"]["p_deficient_monsoon"], result["dry_spell_risk"]["p_ge7_consecutive_dry_days_next14"],
              result["dry_spell_risk"]["p_ge10_consecutive_dry_days_next14"], result["overall_climate_stress"]["probability"],
              result["soil_water"]["relative_available_water_in_14d"]):
        assert 0.0 <= v <= 1.0
    assert result["dry_spell_risk"]["p_ge10_consecutive_dry_days_next14"] <= \
        result["dry_spell_risk"]["p_ge7_consecutive_dry_days_next14"] + 1e-12


def test_explanations_and_warnings_present(result):
    assert len(result["explanation"]) >= 3
    assert any("not a guaranteed" in w for w in result["warnings"])


def test_invalid_input_rejected():
    with pytest.raises(ValueError):
        recommend(FarmerInput(district="Pune", land_area=5))
    with pytest.raises(ValueError):
        recommend(FarmerInput(district="Akola", land_area=5, ph=14))
