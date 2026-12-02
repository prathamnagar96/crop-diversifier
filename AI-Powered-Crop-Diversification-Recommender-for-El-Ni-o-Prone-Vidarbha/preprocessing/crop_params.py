"""Crop parameters for the FAO-56 soil-water simulator.

Every value carries its source. Values were extracted from the FAO-56 web edition
(Allen et al., 1998) saved in data/external/fao56/ (x0490e0b.htm = Tables 11/12,
x0490e0e.htm = Table 22). Rooting depth = midpoint of the Table 22 range.

PIGEONPEA IS NOT LISTED IN FAO-56. Its parameters are a flagged PROXY:
Kc from Table 12 "Beans, dry and Pulses"; p and root range from Table 22
"Beans, dry and Pulses"/"Chick pea"; stage lengths = Table 11 "Beans (dry),
May/June, Continental" proportions scaled by 1.5 to an ASSUMED ~165-day
medium-duration crop. Replace with ICRISAT/ICAR-measured values when available.
"""

CROPS = {
    #              Kc_ini Kc_mid Kc_end   L_ini L_dev L_mid L_late  Zr_max_m  p
    "soybean":        dict(kc=(0.40, 1.15, 0.50), L=(15, 15, 40, 15), zr=0.95, p=0.50,
                           src="FAO-56 T12 Soybeans (Kc_ini: legumes group); T11 Soybeans Dec Tropics; T22 0.6-1.3 m"),
    "cotton":         dict(kc=(0.35, 1.175, 0.60), L=(30, 50, 55, 45), zr=1.35, p=0.65,
                           src="FAO-56 T12 Cotton (mid 1.15-1.20, end 0.70-0.50); T11 Cotton April Texas; T22 1.0-1.7 m"),
    "pigeonpea":      dict(kc=(0.40, 1.15, 0.35), L=(30, 45, 60, 30), zr=1.00, p=0.45, proxy=True,
                           src="PROXY: FAO-56 T12 'Beans, dry and Pulses'; T11 Beans(dry) x1.5; T22 dry pulses/chick pea"),
    "rice":           dict(kc=(1.05, 1.20, 0.75), L=(30, 30, 60, 30), zr=0.75, p=0.20,
                           src="FAO-56 T12 Rice (end 0.90-0.60); T11 Rice Tropics; T22 0.5-1.0 m, p=0.20"),
    "kharif_sorghum": dict(kc=(0.30, 1.05, 0.55), L=(20, 35, 40, 30), zr=1.50, p=0.55,
                           src="FAO-56 T12 Sorghum grain (mid 1.00-1.10); T11 Sorghum May/June USA/Pakistan; T22 1.0-2.0 m"),
    "minor_pulses":   dict(kc=(0.40, 1.05, 0.475), L=(20, 30, 30, 20), zr=0.80, p=0.45,
                           src="FAO-56 T12 Green gram and cowpeas (end 0.60-0.35); T11 Green gram; T22 0.6-1.0 m"),
    "maize":          dict(kc=(0.30, 1.20, 0.475), L=(20, 35, 40, 30), zr=1.35, p=0.55,
                           src="FAO-56 T12 Maize field grain (end 0.60-0.35); T11 Maize June Nigeria (humid); T22 1.0-1.7 m"),
    "groundnut":      dict(kc=(0.40, 1.15, 0.60), L=(25, 35, 45, 25), zr=0.75, p=0.50,
                           src="FAO-56 T12 Groundnut; T11 Groundnut Dry West Africa; T22 0.5-1.0 m"),
}
CROP_LIST = list(CROPS)
ZR_MIN_M = 0.15          # initial rooting depth (FAO-56 ch. 8 guidance 0.15-0.20 m)
KC_FALLOW = 0.30         # bare/fallow soil before sowing (model assumption)
INIT_DEPLETION = 0.8     # fraction of TAW depleted on 1 June after the hot season (model assumption)

# Sowing rule used to build historical crop seasons (model assumption, following the common
# extension practice of sowing after ~75 mm of cumulative monsoon rain):
SOW_CUM_RAIN_MM = 75.0
SOW_EARLIEST = (6, 15)   # 15 June
SOW_LATEST = (7, 31)     # 31 July

# Farmer-facing sowing periods -> nominal sowing day (month, day)
SOWING_PERIODS = {"early": (6, 22), "normal": (7, 8), "late": (7, 24), "monsoon_onset": None}

# Economics: CACP Minimum Support Price and projected cost (A2+FL, Rs/quintal), Kharif
# Marketing Season 2026-27, PIB release PRID 2260618 (saved in data/external/pib_msp/).
# DLD yields are rice (milled) and cotton lint, so conversion factors are applied:
PADDY_TO_RICE = 0.67       # ASSUMPTION: standard milling out-turn used for paddy->rice
KAPAS_TO_LINT = 0.34       # ASSUMPTION: typical ginning out-turn for kapas->lint
MSP_ROWS = {  # crop -> PIB row label(s)
    "soybean": ["Soybean (Yellow)"], "cotton": ["Cotton"], "pigeonpea": ["Tur /Arhar"],
    "rice": ["Paddy"], "kharif_sorghum": ["Jowar"], "minor_pulses": ["Moong", "Urad"],
    "maize": ["Maize"], "groundnut": ["Groundnut"],
}
