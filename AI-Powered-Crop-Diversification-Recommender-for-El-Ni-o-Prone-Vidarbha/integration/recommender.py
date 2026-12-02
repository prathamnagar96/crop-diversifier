"""INTEGRATED DECISION LAYER - climate-aware crop diversification for one farmer.

How the four selected models are combined (no concatenate-and-classify step):

 1. Scenario set. Every historical season 1981..last-IMD-year is an analog scenario.
    Observed weather from 1 June up to the issue date replaces the analog's first days
    (so all scenarios share today's soil-water state); the analog supplies the rest.
 2. MODEL 2 weights the scenarios: w_k ∝ N(dep_k ; mu, sigma), the density of the
    analog's observed JJAS departure under Model 2's predictive distribution for the
    farmer's district (conditional analog resampling; cf. Rajagopalan & Lall 1999).
 3. MODEL 3 re-weights them: analogs whose next-14-day window contains a >=7-day dry
    run get weight ∝ P7/p0, the others ∝ (1-P7)/(1-p0)  (importance re-weighting to
    match the dry-spell forecast, p0 = weighted analog frequency).
 4. FAO-56 physics + MODEL 1: for each scenario and candidate crop, the simulator
    (farmer soil class, irrigation, sowing date) produces stage-wise water stress and
    weather aggregates; Model 1 turns them into a relative-yield prediction.
    Net return = yield x MSP(2026-27) - cost(A2+FL) x trend yield   [Rs/ha].
 5. MODEL 4 gives the soil-water status now and 14 days ahead for the leading crop.
 6. Optimiser: maximise (1-lam) E[R] + lam ES_alpha[R] (expected shortfall = mean of the
    worst alpha share of weighted scenarios; Rockafellar & Uryasev 2000) over land shares,
    with feasibility, max/min share, crop-count and rotation constraints. Solved exactly
    as an LP (HiGHS) for every admissible crop subset.
The allocation percentages are the LP solution - nothing is hard-coded.
"""
import itertools
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import linprog

ROOT = Path(__file__).resolve().parents[1]
for p in ("preprocessing", "training", "inference"):
    sys.path.insert(0, str(ROOT / p))
import data_access  # noqa: E402
import model_runners as mr  # noqa: E402
import seasons  # noqa: E402
from config import PROCESSED, VIDARBHA_DISTRICTS  # noqa: E402
from crop_params import CROP_LIST, SOWING_PERIODS  # noqa: E402
from fao56_sim import simulate, stress_summary  # noqa: E402

RISK_LAMBDA = {"cautious": 0.7, "balanced": 0.4, "return_seeking": 0.1}
ALPHA = 0.2
MAX_SHARE, MIN_SHARE = 0.6, 0.10
ROTATION_CAP = 0.4           # expert soft rule: same crop as last season capped at 40% of land
ACRE_PER_HA = 2.4710538
CROP_LABEL = {"soybean": "Soybean", "cotton": "Cotton", "pigeonpea": "Pigeonpea (tur)", "rice": "Paddy (rice)",
              "kharif_sorghum": "Kharif sorghum (jowar)", "minor_pulses": "Green gram / black gram",
              "maize": "Maize", "groundnut": "Groundnut"}


@dataclass
class FarmerInput:
    district: str
    land_area: float
    area_unit: str = "acre"                 # 'acre' | 'ha'
    soil_type: str = "unknown"              # deep_black | medium_black | shallow | red_lateritic | unknown
    irrigation: str = "none"                # none | protective | assured
    previous_crop: str | None = None
    sowing_period: str = "normal"           # early | normal | late | monsoon_onset
    ph: float | None = None
    n_kg_ha: float | None = None
    p_kg_ha: float | None = None
    k_kg_ha: float | None = None
    p_unit: str = "P2O5"                    # as printed on the Soil Health Card: 'P' or 'P2O5'
    k_unit: str = "K2O"                     # 'K' or 'K2O'
    risk_preference: str = "balanced"
    season_year: int = 2026
    issue_date: str | None = None           # default: 1 July of season_year (at-sowing plan)
    actual_sowing_date: str | None = None   # optional in-season sowing date for Model 4
    selected_crop: str | None = None        # optional crop for in-season surveillance
    warnings: list = field(default_factory=list)

    def validate(self):
        if self.district not in VIDARBHA_DISTRICTS:
            raise ValueError(f"district must be one of {VIDARBHA_DISTRICTS}")
        if self.land_area <= 0:
            raise ValueError("land_area must be positive")
        for name, val, lo, hi in (("pH", self.ph, 3.5, 10.5), ("N", self.n_kg_ha, 0, 1500),
                                  ("P", self.p_kg_ha, 0, 400), ("K", self.k_kg_ha, 0, 2000)):
            if val is not None and not lo <= val <= hi:
                raise ValueError(f"{name}={val} outside plausible range [{lo}, {hi}]")
        if self.irrigation not in ("none", "protective", "assured"):
            raise ValueError("irrigation must be none | protective | assured")
        if self.sowing_period not in SOWING_PERIODS:
            raise ValueError(f"sowing_period must be one of {list(SOWING_PERIODS)}")
        if self.risk_preference not in RISK_LAMBDA:
            raise ValueError(f"risk_preference must be one of {list(RISK_LAMBDA)}")


# ----------------------------------------------------------------- helpers
def soil_fertility_notes(f: FarmerInput) -> list:
    """Soil Health Card style fertility classes. Thresholds are the commonly used Indian soil-test
    ratings (available N 280/560, P2O5 ~23/56 [= P 10/25], K2O 135/335 kg/ha [= K 108/280]); they
    must be checked against the official SHC rating chart before field use. Advisory only - these
    values do NOT change the model-predicted yields."""
    notes = []
    if f.n_kg_ha is not None:
        notes.append(f"Available N {f.n_kg_ha:.0f} kg/ha: " + ("low" if f.n_kg_ha < 280 else "medium" if f.n_kg_ha <= 560 else "high"))
    if f.p_kg_ha is not None:
        p = f.p_kg_ha if f.p_unit == "P" else f.p_kg_ha / 2.29
        notes.append(f"Available P {p:.1f} kg/ha (as P): " + ("low" if p < 10 else "medium" if p <= 25 else "high"))
    if f.k_kg_ha is not None:
        k = f.k_kg_ha if f.k_unit == "K" else f.k_kg_ha / 1.205
        notes.append(f"Available K {k:.0f} kg/ha (as K): " + ("low" if k < 108 else "medium" if k <= 280 else "high"))
    if f.ph is not None:
        if f.ph < 5.5:
            notes.append(f"pH {f.ph}: strongly acidic - liming and acid-tolerant crops advisable; seek local advice")
        elif f.ph > 8.5:
            notes.append(f"pH {f.ph}: alkaline/possibly sodic - salinity/sodicity test advisable (e.g. Purna valley soils)")
        else:
            notes.append(f"pH {f.ph}: within the range where the modelled Kharif crops are commonly grown")
    return notes


LEVEL_CLAMP = (0.8, 1.25)     # trend level kept within this factor of the last-5-year median yield
MIN_LOCAL_SHARE = 0.01        # crop must occupy >= 1% of the district's area of the 8 Kharif crops
RESID_REPLICATES = 10         # Model 1 residual draws per analog season


def crop_levels(district):
    """Trend yield level (log kg/ha, DLD units) per crop: linear trend of log-yield over the last
    <=10 DLD years evaluated one year after the last observation (the same one-step-ahead definition
    used for Model 1's target), clamped to LEVEL_CLAMP x the median of the last 5 yields so that a
    steep recent trend is not extrapolated into implausible levels."""
    p = pd.read_parquet(PROCESSED / "crop_panel.parquet")
    dld = p[p.district == district]
    recent = dld[dld.year >= dld.year.max() - 9]
    total_area = recent.groupby("year").area_kha.sum().mean()
    out, info = {}, {}
    for c in CROP_LIST:
        g = dld[dld.crop == c].sort_values("year").tail(10)
        if len(g) >= 5:
            b, a = np.polyfit(g.year, g.log_yield, 1)
            med = np.log(g.yield_kg_ha.tail(5).median())
            out[c] = float(np.clip(a + b * (g.year.max() + 1), med + np.log(LEVEL_CLAMP[0]), med + np.log(LEVEL_CLAMP[1])))
            info[c] = {"n_years": len(g), "last_year": int(g.year.max()), "area_kha_mean": float(g.area_kha.mean()),
                       "local_share": float(recent[recent.crop == c].groupby("year").area_kha.sum().mean() / total_area)}
    return out, info


def residual_draws(n_scen: int, reps: int, seed: int = 42) -> np.ndarray:
    """Out-of-sample Model 1 residual vectors (2008-2019 expanding-window test), resampled JOINTLY
    across crops for a district-year so the correlation of unexplained shocks (pests, management,
    reporting) between crops is preserved. Missing crop entries are drawn from that crop's own
    residuals. Returns [n_crops, n_scen*reps]."""
    b = mr.bundle("model_01/best_model.joblib")
    t = pd.read_csv(ROOT / "models/model_01/test_predictions.csv")
    t = t[t.algorithm == b["algo"]]
    t["res"] = t.y_anom - t.pred
    piv = t.pivot_table(index=["district", "year"], columns="crop", values="res").reindex(columns=CROP_LIST)
    rng = np.random.default_rng(seed)
    rows = rng.integers(0, len(piv), size=n_scen * reps)
    R = piv.to_numpy()[rows].T.copy()
    for i, c in enumerate(CROP_LIST):
        pool = piv[c].dropna().to_numpy()
        miss = np.isnan(R[i])
        R[i, miss] = rng.choice(pool, miss.sum()) if len(pool) else 0.0
    return R


def feasibility(f: FarmerInput, info: dict) -> dict:
    """Data-driven + explicit agronomic constraints. Returns crop -> reason (None = feasible)."""
    reasons = {}
    for c in CROP_LIST:
        if c not in info:
            reasons[c] = "not grown at scale in this district in ICRISAT DLD (fewer than 5 valid years)"
        elif info[c]["local_share"] < MIN_LOCAL_SHARE:
            note = " (DLD groundnut yields also include irrigated summer groundnut)" if c == "groundnut" else ""
            reasons[c] = f"minor locally ({info[c]['local_share']*100:.1f}% of the district's Kharif area in DLD){note}"
        elif c == "rice" and f.irrigation == "none" and f.soil_type in ("shallow",):
            reasons[c] = "rainfed paddy is not suitable on shallow soils"
        else:
            reasons[c] = None
    return reasons


def build_scenarios(f: FarmerInput, issue: pd.Timestamp):
    """Daily arrays [SEASON_DAYS, K] mixing observed weather (<issue) with each analog year."""
    year = f.season_year
    rain_ext = data_access.extended_rain(str((issue - pd.Timedelta(days=1)).date()))
    last_imd_year = int(pd.read_parquet(PROCESSED / "rain_daily.parquet").date.dt.year.max())
    analogs = [y for y in range(1981, last_imd_year) if y != year]     # full season incl. January needed
    arr, idx = seasons.season_arrays(analogs, districts=[f.district])
    start = pd.Timestamp(year, 6, 1)
    n_obs = max((issue - start).days, 0)
    obs_dates = pd.date_range(start, periods=n_obs)
    w = data_access.weather()
    wd = w[w.district == f.district].set_index("date").reindex(obs_dates)
    rd = rain_ext[rain_ext.district == f.district].set_index("date").reindex(obs_dates)
    if n_obs:
        arr["rain_mm"][:n_obs, :] = np.nan_to_num(rd.rain_mm.values)[:, None]
        for col, src in (("et0_mm", "et0_mm"), ("tmax", "tmax"), ("vpd_kpa", "vpd_kpa"), ("rs", "rs")):
            vals = wd[src].values
            ok = ~np.isnan(vals)
            arr[col][:n_obs][ok, :] = vals[ok][:, None]
    sources = rd.source.value_counts().to_dict() if n_obs else {}
    return arr, idx, n_obs, sources


def analog_departures(district, years):
    r = pd.read_parquet(PROCESSED / "rain_daily.parquet")
    r = r[(r.district == district) & r.date.dt.month.between(6, 9)]
    j = r.groupby(r.date.dt.year).rain_mm.sum()
    b = mr.bundle("model_02/jun1/best_model.joblib")
    return 100 * (j.reindex(years).values / b["normals"][district] - 1)


def solve_subset(R, pi, crops_idx, lam, alpha, caps, mins):
    """LP: max (1-lam) sum_s pi_s R_s + lam (eta - 1/alpha sum_s pi_s u_s),  R_s = sum_c w_c R[c,s]."""
    C, S = len(crops_idx), R.shape[1]
    Rsub = R[crops_idx]
    # variables: w (C), eta (1), u (S)
    c = np.concatenate([-(1 - lam) * (Rsub @ pi), [-lam], lam / alpha * pi])
    A_ub = np.hstack([-Rsub.T, np.ones((S, 1)), -np.eye(S)])      # eta - R_s - u_s <= 0
    b_ub = np.zeros(S)
    A_eq = np.concatenate([np.ones(C), [0.0], np.zeros(S)])[None, :]
    bounds = [(mins[i], caps[i]) for i in range(C)] + [(None, None)] + [(0, None)] * S
    res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=[1.0], bounds=bounds, method="highs")
    if not res.success:
        return None
    w = res.x[:C]
    rs = w @ Rsub
    order = np.argsort(rs)
    cum = np.cumsum(pi[order])
    tail = order[: max(1, np.searchsorted(cum, alpha) + 1)]
    es = float(np.average(rs[tail], weights=pi[tail]))
    return {"w": w, "objective": -res.fun, "expected": float(pi @ rs), "es": es}


def optimise(R, pi, crops, feasible, lam, max_k, prev_crop, min_k=2):
    """Enumerate admissible crop subsets (min_k..max_k crops) and solve each LP exactly.
    min_k=2 with MAX_SHARE=0.6 is the diversification constraint; min_k=1 (caps 1.0) is used only
    to compute the best single-crop REFERENCE for the diversification-benefit statement."""
    cand = [i for i, c in enumerate(crops) if feasible[c]]
    plans = []
    for k in range(min_k, min(max_k, len(cand)) + 1):
        for sub in itertools.combinations(cand, k):
            names = [crops[i] for i in sub]
            caps = [1.0 if k == 1 else MAX_SHARE for _ in sub]
            caps = [min(cp, ROTATION_CAP) if n == prev_crop and k > 1 else cp for cp, n in zip(caps, names)]
            mins = [MIN_SHARE if k > 1 else 1.0 for _ in sub]
            if sum(caps) < 1 - 1e-9:
                continue
            sol = solve_subset(R, pi, list(sub), lam, ALPHA, caps, mins)
            if sol:
                plans.append({"crops": names, **sol})
    plans.sort(key=lambda p: -p["objective"])
    return plans


def round_shares(w, step=0.05):
    r = np.round(np.asarray(w) / step) * step
    r[np.argmax(w)] += 1 - r.sum()
    return np.clip(r, 0, 1)


# ----------------------------------------------------------------- main entry
def recommend(f: FarmerInput) -> dict:
    f.validate()
    issue = pd.Timestamp(f.issue_date) if f.issue_date else pd.Timestamp(f.season_year, 7, 1)
    notes = []
    soil_d = pd.read_parquet(PROCESSED / "soil_district.parquet").set_index("district")
    classes = pd.read_parquet(PROCESSED / "soil_classes.parquet").set_index("soil_class")
    defaults_used = []
    soil_class = f.soil_type
    if soil_class == "unknown":
        soil_class = soil_d.loc[f.district, "dominant_soil_class"]
        defaults_used.append(f"soil type: district-dominant class '{soil_class}' (FAO HWSD v2)")
    if f.ph is None:
        defaults_used.append(f"pH: district HWSD mean {soil_d.loc[f.district, 'ph']:.1f} (not used in yield model)")
    srow = classes.loc[soil_class]
    lam = RISK_LAMBDA[f.risk_preference]
    area_ha = f.land_area / ACRE_PER_HA if f.area_unit == "acre" else f.land_area
    max_k = 2 if area_ha < 0.8 else 3

    # ---- Model 2: seasonal climate risk
    m2 = mr.seasonal_risk(f.season_year, issue).loc[f.district]
    # ---- Model 3: dry-spell risk next 14 days
    m3 = mr.dry_spell_risk(issue).loc[f.district]

    # ---- scenarios
    arr, idx, n_obs, rain_sources = build_scenarios(f, issue)
    years = idx.year.values
    dep = analog_departures(f.district, years)
    w2 = np.exp(-0.5 * ((dep - m2.pred_dep) / m2.sd) ** 2)
    w2 = w2 / w2.sum()
    t0 = n_obs
    dry7 = np.array([seasons.max_dry_run(arr["rain_mm"][t0:t0 + 14, k]) >= 7 for k in range(len(years))])
    p0 = float(w2 @ dry7)
    if 0 < p0 < 1:
        w3 = w2 * np.where(dry7, m3.p7 / p0, (1 - m3.p7) / (1 - p0))
    else:
        w3 = w2.copy()
    pi = w3 / w3.sum()
    ess = float(1 / np.sum(pi ** 2))

    # ---- sowing date(s)
    if f.actual_sowing_date:
        actual_sow_date = pd.Timestamp(f.actual_sowing_date)
        if actual_sow_date.year != f.season_year or not (6 <= actual_sow_date.month <= 8):
            raise ValueError("actual_sowing_date must fall between June and August of season_year")
        sow = np.full(len(years), (actual_sow_date - pd.Timestamp(f.season_year, 6, 1)).days)
    else:
        sp = SOWING_PERIODS[f.sowing_period]
        if sp is None:
            sow = seasons.sowing_index(arr["rain_mm"], [f.season_year] * len(years))
        else:
            sow = np.full(len(years), (pd.Timestamp(f.season_year, *sp) - pd.Timestamp(f.season_year, 6, 1)).days)
    if f.actual_sowing_date:
        sow_date = pd.Timestamp(f.actual_sowing_date)
    elif SOWING_PERIODS[f.sowing_period] is None:
        sow = seasons.sowing_index(arr["rain_mm"], [f.season_year] * len(years))
        sow_date = pd.Timestamp(f.season_year, 6, 1) + pd.Timedelta(days=int(np.median(sow)))
    else:
        sow_date = pd.Timestamp(f.season_year, 6, 1) + pd.Timedelta(days=int(np.median(sow)))

    # ---- physics + Model 1 per crop and scenario
    levels, info = crop_levels(f.district)
    feas_reason = feasibility(f, info)
    feasible = {c: r is None for c, r in feas_reason.items()}
    prices = pd.read_parquet(PROCESSED / "prices.parquet").set_index("crop")
    # district JJAS normal over 1981-1994, exactly as in Model 1 training
    rdl =pd.read_parquet(PROCESSED / "rain_daily.parquet")
    rdl = rdl[(rdl.district == f.district) & rdl.date.dt.month.between(6, 9) & rdl.date.dt.year.between(1981, 1994)]
    rain_normal = rdl.groupby(rdl.date.dt.year).rain_mm.sum().mean()
    K = len(years)
    M = RESID_REPLICATES
    pi_full = np.repeat(pi, M) / M                         # scenario = analog season x residual replicate
    resid = residual_draws(K, M)                            # [crops, K*M], joint across crops
    R = np.zeros((len(CROP_LIST), K * M))
    ry = np.zeros((len(CROP_LIST), K * M))
    stress = np.zeros((len(CROP_LIST), K))
    crop_detail = {}
    for i, c in enumerate(CROP_LIST):
        sim = simulate(arr["rain_mm"], arr["et0_mm"], sow, [c] * K, np.full(K, srow.theta_fc),
                       np.full(K, srow.theta_wp), np.full(K, srow.zr_cap_m), np.full(K, srow.curve_number),
                       f.irrigation)
        st = stress_summary(sim, [c] * K)
        feats = []
        for k in range(K):
            fk = {**{n: float(v[k]) for n, v in st.items()}, **seasons.stage_weather_features(arr, sim, k)}
            fk["sow_doy"] = pd.Timestamp(f.season_year, 6, 1).dayofyear + int(sow[k])
            fk["rain_normal_jjas"] = rain_normal
            fk["rain_jjas_dep"] = fk["rain_jjas"] / rain_normal - 1
            fk["soil_clay"] = soil_d.loc[f.district, "clay"]
            fk["soil_awc"] = soil_d.loc[f.district, "theta_fc"] - soil_d.loc[f.district, "theta_wp"]
            fk["trend_prior"] = levels.get(c, np.nan)
            fk["y_anom_lag1"] = np.nan
            fk["crop"] = c
            feats.append(fk)
        F = pd.DataFrame(feats)
        stress[i] = 1 - F.eta_etc.values
        if not feasible[c]:
            continue
        anom_climate = mr.yield_anomaly(F)                        # Model 1, climate-driven part [K]
        anom = np.repeat(anom_climate, M) + resid[i]              # + unexplained part (joint residuals)
        yld = np.exp(levels[c] + anom)
        pr = prices.loc[c]
        cost_ha = np.exp(levels[c]) * pr.cost_rs_per_kg_dld_unit
        R[i] = (yld * pr.msp_rs_per_kg_dld_unit - cost_ha) / 1000.0           # thousand Rs/ha
        ry[i] = np.exp(anom)
        order = np.argsort(R[i])
        cum = np.cumsum(pi_full[order])
        tail = order[: max(1, np.searchsorted(cum, ALPHA) + 1)]
        o = np.argsort(ry[i])
        med_ry = float(ry[i][o][np.searchsorted(np.cumsum(pi_full[o]), 0.5)])
        crop_detail[c] = {
            "median_relative_yield": med_ry,
            "expected_relative_yield": float(pi_full @ ry[i]),     # mean > median (log-normal-like spread)
            "climate_only_relative_yield": float(pi @ np.exp(anom_climate)),
            "relative_yield_p10": float(np.quantile(ry[i], 0.1)),
            "expected_yield_kg_ha": float(pi_full @ yld), "trend_yield_kg_ha": float(np.exp(levels[c])),
            "expected_net_return_k_rs_ha": float(pi_full @ R[i]),
            "worst20pct_net_return_k_rs_ha": float(np.average(R[i][tail], weights=pi_full[tail])),
            "mean_season_water_stress": float(pi @ stress[i]),
            "local_share_of_kharif_area": info[c]["local_share"],
            "yield_unit_note": {"cotton": "lint", "rice": "milled rice"}.get(c, "grain")}

    # ---- optimise (diversified plans only); best single crop kept as a reference
    plans = optimise(R, pi_full, CROP_LIST, feasible, lam, max_k, f.previous_crop, min_k=2)
    if not plans:
        raise RuntimeError("no feasible diversified plan (fewer than 2 feasible crops)")
    best = plans[0]
    alt = next((p for p in plans[1:] if set(p["crops"]) != set(best["crops"])), None)
    single = optimise(R, pi_full, CROP_LIST, feasible, lam, 1, None, min_k=1)
    best_single = single[0] if single else None

    def plan_view(p):
        shares = round_shares(p["w"])
        items = [{"crop": c, "label": CROP_LABEL[c], "share": float(s), "area": float(s * f.land_area)}
                 for c, s in zip(p["crops"], shares) if s > 0]
        items.sort(key=lambda d: -d["share"])
        return {"allocation": items, "expected_net_return_k_rs_ha": p["expected"],
                "worst20pct_net_return_k_rs_ha": p["es"], "objective": p["objective"]}

    # ---- Model 4: soil water for the leading crop
    lead = f.selected_crop if f.selected_crop in CROP_LIST else max(zip(best["crops"], best["w"]),
                                                                      key=lambda x: x[1])[0]
    rain_obs, et0_obs = arr["rain_mm"][:, 0], arr["et0_mm"][:, 0]
    hist = data_access.extended_rain(str((issue - pd.Timedelta(days=1)).date()))
    hist = hist[(hist.district == f.district) & (hist.date < issue)].rain_mm.values[-30:]
    m4 = mr.soil_water_forecast(f.district, lead, srow, f.irrigation, min(sow_date, issue), issue, rain_obs,
                                et0_obs, hist)
    if sow_date > issue:
        notes.append("Planned sowing is after the issue date: Model 4 soil-water forecast assumes sowing on the issue date.")

    # ---- overall climate stress (integrated, scenario-based)
    port_w = np.zeros(len(CROP_LIST))
    for c, w in zip(best["crops"], best["w"]):
        port_w[CROP_LIST.index(c)] = w
    port_stress = port_w @ stress                           # per analog season [K]
    thresh = np.quantile(port_stress, 0.75)                 # unweighted analog 75th percentile
    p_stress = float(pi @ (port_stress > thresh))

    def cls3(v, lo, hi, labels=("Low", "Moderate", "High")):
        return labels[0] if v < lo else labels[1] if v < hi else labels[2]

    p0_def = float(m2.p_deficient_climatology)
    result = {
        "input": {k: v for k, v in asdict(f).items() if k != "warnings"},
        "issue_date": str(issue.date()),
        "soil_class_used": soil_class, "max_crops": max_k,
        "climate_risk": {
            "class": cls3(m2.p_deficient, p0_def, 2 * p0_def),
            "p_deficient_monsoon": float(m2.p_deficient), "p_deficient_climatology": p0_def,
            "predicted_jjas_departure_pct": float(m2.pred_dep), "predictive_sd_pct": float(m2.sd),
            "nino34_latest": float(m2.nino34_latest), "tierA_predicted_oni_jas": float(m2.tierA_oni_jas),
            "dmi_latest": float(m2.dmi_latest), "model": f"Model 2 ({m2.issue_model})",
            "skill_note": "Model 2 did not beat climatology in 1981-2025 rolling-origin tests; treat as a small shift."},
        "dry_spell_risk": {"class": cls3(m3.p7, 0.2, 0.4), "p_ge7_consecutive_dry_days_next14": float(m3.p7),
                           "p_ge10_consecutive_dry_days_next14": float(m3.p10),
                           "climatology_p_ge7": float(m3.p7_climatology),
                           "data_as_of": str(m3["data_as_of"]),
                           "window": f"{(issue).date()} to {(issue + pd.Timedelta(days=13)).date()}",
                           "rain_input_source": m3.rain_source_last14},
        "soil_water": {"class": cls3(m4["raw_frac_14d"], 0.3, 0.6, ("Low", "Moderate", "Good")),
                       "relative_available_water_now": m4["raw_frac_now"],
                       "relative_available_water_in_14d": m4["raw_frac_14d"], "crop": lead, "model": m4["model"]},
        "overall_climate_stress": {"class": cls3(p_stress, 0.25, 0.4), "probability": p_stress,
                                   "definition": "weighted probability that the plan's season water stress exceeds "
                                                 "the upper quartile of all historical analog seasons (0.25 = climatology)"},
        "recommended_plan": plan_view(best),
        "alternative_plan": plan_view(alt) if alt else None,
        "best_single_crop": plan_view(best_single) if best_single else None,
        "diversification_benefit_k_rs_ha": (best["es"] - best_single["es"]) if best_single else None,
        "crop_suitability": {c: {**crop_detail.get(c, {}), "feasible": feasible[c], "reason": feas_reason[c]}
                             for c in CROP_LIST},
        "scenarios": {"n_analog_years": K, "residual_replicates_per_year": M, "n_scenarios": K * M,
                      "effective_sample_size": ess, "sowing_date": str(sow_date.date()),
                      "observed_days_used": n_obs, "observed_rain_sources": rain_sources,
                      "top_weighted_analogs": [int(y) for y in years[np.argsort(-pi)[:5]]]},
        "confidence": None, "soil_fertility_notes": soil_fertility_notes(f), "defaults_used": defaults_used,
        "notes": notes,
    }
    rs = mr.m1_residual_sd()
    result["confidence"] = {
        "model1_residual_sd_log_yield": {c: float(v) for c, v in rs.items()},
        "level": "low" if ess < 15 else "moderate",
        "statement": "District-scale model; yield predictions explain ~13% of yield-anomaly variance out of sample "
                     "(Model 1 R2), and the seasonal outlook has no demonstrated skill over climatology."}
    result["explanation"] = explain(result)
    result["warnings"] = warnings(result, rain_sources)
    return result


def explain(r: dict) -> list:
    plan = r["recommended_plan"]["allocation"]
    cs = r["crop_suitability"]
    lines = []
    for it in plan:
        d = cs[it["crop"]]
        lines.append(f"{it['label']} ({it['share']*100:.0f}%): typical-season yield {d['median_relative_yield']*100:.0f}% "
                     f"of the recent district trend (1 season in 10 below {d['relative_yield_p10']*100:.0f}%); "
                     f"expected net return Rs {d['expected_net_return_k_rs_ha']:.1f}k/ha, about "
                     f"Rs {d['worst20pct_net_return_k_rs_ha']:.1f}k/ha in the worst 20% of seasons like this one.")
    if r["diversification_benefit_k_rs_ha"] is not None and r["best_single_crop"]:
        bs = r["best_single_crop"]["allocation"][0]["label"]
        de = r["recommended_plan"]["expected_net_return_k_rs_ha"] - r["best_single_crop"]["expected_net_return_k_rs_ha"]
        lines.append(f"Compared with growing only {bs} (the best single crop), this mix changes the bad-season "
                     f"(worst 20%) return by Rs {r['diversification_benefit_k_rs_ha']:+.1f}k/ha and the expected "
                     f"return by Rs {de:+.1f}k/ha.")
    rejected = [f"{CROP_LABEL[c]} ({v['reason']})" for c, v in cs.items() if not v["feasible"]]
    if rejected:
        lines.append("Not considered: " + "; ".join(rejected) + ".")
    cr = r["climate_risk"]
    lines.append(f"Monsoon outlook: {cr['p_deficient_monsoon']*100:.0f}% chance of a deficient (>=20% below normal) "
                 f"monsoon vs {cr['p_deficient_climatology']*100:.0f}% normally; latest Nino-3.4 anomaly "
                 f"{cr['nino34_latest']:+.2f} C.")
    ds = r["dry_spell_risk"]
    lines.append(f"Next 14 days: {ds['p_ge7_consecutive_dry_days_next14']*100:.0f}% chance of a dry spell of 7+ days "
                 f"(usual {ds['climatology_p_ge7']*100:.0f}%).")
    return lines


def warnings(r: dict, rain_sources: dict) -> list:
    w = ["This is a research prototype built on district-level statistics; it is not a guaranteed or validated "
         "agronomic recommendation. Consult the local KVK / agriculture department before acting.",
         "Prices are 2026-27 MSPs and projected costs (PIB); market prices, pests and diseases are not modelled."]
    if rain_sources.get("power_qm"):
        w.append("IMD gridded rainfall is not yet available for this season; recent rainfall is NASA POWER "
                 "reanalysis mapped to IMD statistics, which under-counts dry days.")
    if r["scenarios"]["effective_sample_size"] < 15:
        w.append("Few historical seasons resemble the forecast; uncertainty is high.")
    crops_in_plan = {c["crop"] for c in r["recommended_plan"]["allocation"]}
    if "pigeonpea" in crops_in_plan:
        w.append("Pigeonpea water-use parameters are a documented proxy (not listed in FAO-56).")
    if "groundnut" in crops_in_plan:
        w.append("Groundnut yields in the ICRISAT DLD are all-season totals that include irrigated summer "
                 "groundnut, so rainfed Kharif groundnut returns may be overstated.")
    if "maize" in crops_in_plan:
        w.append("Maize yields in the ICRISAT DLD combine seasons; the maize panel is small (69 district-years).")
    return w


def format_text(r: dict) -> str:
    i = r["input"]
    unit = "acres" if i["area_unit"] == "acre" else "ha"
    L = [f"District: {i['district']}", f"Land: {i['land_area']} {unit}", f"Irrigation: {i['irrigation']}",
         f"Soil: {r['soil_class_used']}   Sowing: {i['sowing_period']} (~{r['scenarios']['sowing_date']})",
         f"Issue date: {r['issue_date']}", "",
         f"Climate risk (monsoon): {r['climate_risk']['class']}  "
         f"(P deficient {r['climate_risk']['p_deficient_monsoon']*100:.0f}% vs {r['climate_risk']['p_deficient_climatology']*100:.0f}% normal)",
         f"Dry-spell risk (next 14 d): {r['dry_spell_risk']['class']}  "
         f"(P >=7 dry days {r['dry_spell_risk']['p_ge7_consecutive_dry_days_next14']*100:.0f}%, "
         f">=10: {r['dry_spell_risk']['p_ge10_consecutive_dry_days_next14']*100:.0f}%)",
         f"Soil-water availability: {r['soil_water']['class']}  "
         f"(now {r['soil_water']['relative_available_water_now']*100:.0f}%, in 14 d {r['soil_water']['relative_available_water_in_14d']*100:.0f}% of capacity)",
         f"Overall climate stress: {r['overall_climate_stress']['class']} ({r['overall_climate_stress']['probability']*100:.0f}%)",
         "", "Recommended diversification:"]
    for k, it in enumerate(r["recommended_plan"]["allocation"], 1):
        L.append(f"  Crop {k}: {it['label']:<26s} Allocation: {it['share']*100:4.0f}%  ({it['area']:.2f} {unit})")
    p = r["recommended_plan"]
    L.append(f"  Expected net return: Rs {p['expected_net_return_k_rs_ha']:.1f}k/ha; worst-20% seasons: "
             f"Rs {p['worst20pct_net_return_k_rs_ha']:.1f}k/ha")
    if r["alternative_plan"]:
        L.append("Alternative plan: " + ", ".join(f"{it['label']} {it['share']*100:.0f}%" for it in r["alternative_plan"]["allocation"]))
    L += ["", "Why:"] + [f"  - {x}" for x in r["explanation"]]
    if r["soil_fertility_notes"]:
        L += ["Soil test notes:"] + [f"  - {x}" for x in r["soil_fertility_notes"]]
    L += [f"Confidence: {r['confidence']['level']} (effective analog seasons {r['scenarios']['effective_sample_size']:.0f})"]
    L += ["Warnings:"] + [f"  ! {x}" for x in r["warnings"]]
    if r["defaults_used"]:
        L += ["Defaults used: " + "; ".join(r["defaults_used"])]
    return "\n".join(L)
