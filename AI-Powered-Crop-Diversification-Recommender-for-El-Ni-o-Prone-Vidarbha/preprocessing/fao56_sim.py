"""FAO-56 single-crop-coefficient root-zone water balance (PHYSICS-BASED SIMULATION).

This is a deterministic simulator, not a machine-learning model. It follows
Allen et al. (1998) FAO-56 chapters 6-8:
  ETc = Kc(t) * ET0                                   (eq. 56; Kc curve fig. 25)
  TAW = 1000 (theta_fc - theta_wp) Zr                 (eq. 82)
  RAW = p TAW, p adjusted: p = p_tab + 0.04 (5 - ETc) (Table 22 footnote)
  Ks  = (TAW - Dr) / ((1 - p) TAW)  when Dr > RAW     (eq. 84)
  Dr_i = Dr_{i-1} - (P - RO) - I + Ks ETc + DP       (eq. 85, DP when Dr < 0)
Runoff RO: SCS curve-number method (USDA-NRCS TR-55), CN-II, Ia = 0.2 S.

Simplifications (documented model assumptions):
  * The profile depth is fixed at Zmax = min(crop Zr_max, soil depth cap); roots grow
    linearly from ZR_MIN to Zr_max over the development stage, and the depletion
    FRACTION is assumed uniform with depth, so Ks depends on Dr/TAW(Zmax).
  * Before sowing the soil is fallow (Kc = KC_FALLOW, evaporation reduced linearly
    with depletion). Simulation starts 1 June with INIT_DEPLETION of TAW.
  * Irrigation: 'none'; 'protective' = refill to FC when Dr > RAW during the mid
    stage, at most 2 events; 'assured' = refill whenever Dr > RAW after sowing.
  * Rice is simulated with the same upland bucket (no ponding) - a known limitation.
All runs are vectorised: arrays have shape [days, runs].
"""
import numpy as np

from crop_params import CROPS, INIT_DEPLETION, KC_FALLOW, ZR_MIN_M

IRRIGATION = {"none": 0, "protective": 1, "assured": 2}


def kc_curve(das, kc, L):
    """Kc for days-after-sowing arrays (das < 0 -> NaN)."""
    kc_ini, kc_mid, kc_end = kc
    l1, l2, l3, l4 = L
    out = np.full(das.shape, np.nan)
    a = (das >= 0) & (das < l1)
    out[a] = kc_ini
    b = (das >= l1) & (das < l1 + l2)
    out[b] = kc_ini + (das[b] - l1) / l2 * (kc_mid - kc_ini)
    c = (das >= l1 + l2) & (das < l1 + l2 + l3)
    out[c] = kc_mid
    d = (das >= l1 + l2 + l3) & (das < sum(L))
    out[d] = kc_mid + (das[d] - l1 - l2 - l3) / l4 * (kc_end - kc_mid)
    return out


def stage_of(das, L):
    """0 pre-sowing, 1 initial, 2 development, 3 mid-season, 4 late, 5 harvested."""
    edges = np.cumsum((0,) + tuple(L))
    s = np.digitize(das, edges)          # das<0 ->0, [0,l1)->1, ...
    return np.where(das < 0, 0, s)


def curve_number_runoff(p, cn):
    s = 25400.0 / cn - 254.0
    ia = 0.2 * s
    return np.where(p > ia, (p - ia) ** 2 / (p + 0.8 * s), 0.0)


def simulate(rain, et0, sow_idx, crops, theta_fc, theta_wp, zr_cap, cn, irrigation, init_depletion=INIT_DEPLETION,
             d0=None):
    """
    rain, et0   : [T, R] daily arrays starting 1 June (or any start day; sow_idx relative to it)
    sow_idx     : [R] sowing day index
    crops       : list of R crop names
    theta_*, zr_cap (m, NaN = no cap), cn, irrigation ('none'|'protective'|'assured'): [R]
    d0          : optional [R] initial depletion (mm); overrides init_depletion
    Returns dict of [T, R] arrays: Dr, TAW, RAW, Ks, ETc, ETa, runoff, deep_perc, irrig, kc, stage, raw_frac
    """
    rain = np.asarray(rain, float)
    et0 = np.asarray(et0, float)
    T, R = rain.shape
    sow_idx = np.asarray(sow_idx)
    kc_ini = np.array([CROPS[c]["kc"][0] for c in crops])
    zr_max = np.array([CROPS[c]["zr"] for c in crops])
    p_tab = np.array([CROPS[c]["p"] for c in crops])
    zr_cap = np.asarray(zr_cap, float)
    zmax = np.where(np.isnan(zr_cap), zr_max, np.minimum(zr_max, zr_cap))
    taw_full = 1000.0 * (np.asarray(theta_fc) - np.asarray(theta_wp)) * zmax
    irr_mode = np.array([IRRIGATION[i] for i in np.broadcast_to(irrigation, (R,))])

    das = np.arange(T)[:, None] - sow_idx[None, :]
    kc = np.empty((T, R))
    stage = np.empty((T, R), int)
    for c in set(crops):
        m = np.array([x == c for x in crops])
        kc[:, m] = kc_curve(das[:, m], CROPS[c]["kc"], CROPS[c]["L"])
        stage[:, m] = stage_of(das[:, m], CROPS[c]["L"])
    kc = np.where(stage == 0, KC_FALLOW, np.where(stage == 5, KC_FALLOW, kc))
    l_dev_end = np.array([sum(CROPS[c]["L"][:2]) for c in crops])
    zr = np.clip(ZR_MIN_M + (zmax - ZR_MIN_M) * das / l_dev_end[None, :], ZR_MIN_M, zmax)
    zr = np.where(das < 0, zmax, zr)

    out = {k: np.zeros((T, R)) for k in ("Dr", "Ks", "ETc", "ETa", "runoff", "deep_perc", "irrig")}
    dr = taw_full * init_depletion if d0 is None else np.asarray(d0, float).copy()
    n_protect = np.zeros(R)
    for t in range(T):
        etc = kc[t] * et0[t]
        p = np.clip(p_tab + 0.04 * (5.0 - etc), 0.1, 0.8)
        raw = p * taw_full
        crop_on = (stage[t] >= 1) & (stage[t] <= 4)
        ks_crop = np.where(dr > raw, (taw_full - dr) / ((1 - p) * taw_full), 1.0)
        ks_fallow = 1.0 - dr / taw_full
        ks = np.clip(np.where(crop_on, ks_crop, ks_fallow), 0.0, 1.0)
        # irrigation (applied at start of day, refills to field capacity)
        need = crop_on & (dr > raw)
        irr = np.zeros(R)
        prot = need & (irr_mode == 1) & (stage[t] == 3) & (n_protect < 2)
        ass = need & (irr_mode == 2)
        irr[prot | ass] = dr[prot | ass]
        n_protect += prot
        dr = dr - irr
        ro = curve_number_runoff(rain[t], np.asarray(cn, float))
        infil = rain[t] - ro
        # ET cannot take the profile below wilting point (Dr <= TAW)
        eta = np.clip(ks * etc, 0.0, np.maximum(taw_full - (dr - infil), 0.0))
        dr_new = dr - infil + eta                        # FAO-56 eq. 85
        dp = np.where(dr_new < 0, -dr_new, 0.0)          # deep percolation above field capacity
        dr_new = np.maximum(dr_new, 0.0)
        out["Dr"][t], out["Ks"][t], out["ETc"][t], out["ETa"][t] = dr_new, ks, etc, eta
        out["runoff"][t], out["deep_perc"][t], out["irrig"][t] = ro, dp, irr
        dr = dr_new
    out["TAW"] = np.broadcast_to(taw_full, (T, R))
    out["zr"], out["kc"], out["stage"] = zr, kc, stage
    out["raw_frac"] = 1.0 - out["Dr"] / taw_full[None, :]
    return out


def stress_summary(sim, crops):
    """Per-run season stress indices by growth stage (used as Model 1 features)."""
    ks, st = sim["Ks"], sim["stage"]
    res = {}
    for k, name in ((2, "veg"), (3, "mid"), (4, "late")):
        m = st == k
        res[f"stress_{name}"] = np.where(m.any(0), ((1 - ks) * m).sum(0) / np.maximum(m.sum(0), 1), np.nan)
    on = (st >= 1) & (st <= 4)
    res["eta_etc"] = (sim["ETa"] * on).sum(0) / np.maximum((sim["ETc"] * on).sum(0), 1e-9)
    res["days_ks_lt05"] = ((ks < 0.5) & on).sum(0)
    res["runoff_season"] = (sim["runoff"] * on).sum(0)
    res["deep_perc_season"] = (sim["deep_perc"] * on).sum(0)
    res["irrig_season"] = (sim["irrig"] * on).sum(0)
    return res
