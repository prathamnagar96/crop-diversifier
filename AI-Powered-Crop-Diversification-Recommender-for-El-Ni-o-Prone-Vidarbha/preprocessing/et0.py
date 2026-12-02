"""FAO-56 reference evapotranspiration (Allen et al., 1998, FAO Irrigation and
Drainage Paper 56). Equation numbers refer to that publication.

All inputs are daily arrays: temperatures in deg C, Rs in MJ m-2 day-1,
u2 in m s-1 at 2 m, pressure in kPa, latitude in degrees, doy 1..366.
"""
import numpy as np

GSC = 0.0820      # solar constant, MJ m-2 min-1
SIGMA = 4.903e-9  # Stefan-Boltzmann, MJ K-4 m-2 day-1
ALBEDO = 0.23     # grass reference


def sat_vp(t):                               # eq. 11
    return 0.6108 * np.exp(17.27 * t / (t + 237.3))


def extraterrestrial_radiation(lat_deg, doy):  # eqs. 21-25
    phi = np.deg2rad(lat_deg)
    dr = 1 + 0.033 * np.cos(2 * np.pi * doy / 365)
    delta = 0.409 * np.sin(2 * np.pi * doy / 365 - 1.39)
    ws = np.arccos(np.clip(-np.tan(phi) * np.tan(delta), -1, 1))
    return 24 * 60 / np.pi * GSC * dr * (ws * np.sin(phi) * np.sin(delta)
                                         + np.cos(phi) * np.cos(delta) * np.sin(ws))


def penman_monteith(tmax, tmin, tdew, rs, u2, pres_kpa, lat_deg, doy, elev_m):
    tmean = (tmax + tmin) / 2
    delta = 4098 * sat_vp(tmean) / (tmean + 237.3) ** 2          # eq. 13
    gamma = 0.665e-3 * pres_kpa                                   # eq. 8
    es = (sat_vp(tmax) + sat_vp(tmin)) / 2                        # eq. 12
    ea = sat_vp(tdew)                                             # eq. 14
    ra = extraterrestrial_radiation(lat_deg, doy)
    rso = (0.75 + 2e-5 * elev_m) * ra                             # eq. 37
    rns = (1 - ALBEDO) * rs                                       # eq. 38
    rel = np.clip(rs / np.where(rso > 0, rso, np.nan), 0.25, 1.0)
    rnl = SIGMA * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2 \
        * (0.34 - 0.14 * np.sqrt(np.maximum(ea, 0))) * (1.35 * rel - 0.35)   # eq. 39
    rn = rns - rnl                                                # eq. 40, G = 0 for daily steps
    et0 = (0.408 * delta * rn + gamma * 900 / (tmean + 273) * u2 * (es - ea)) \
        / (delta + gamma * (1 + 0.34 * u2))                       # eq. 6
    return np.maximum(et0, 0.0)


def hargreaves(tmax, tmin, lat_deg, doy):                         # eq. 52
    ra = extraterrestrial_radiation(lat_deg, doy)
    tmean = (tmax + tmin) / 2
    return np.maximum(0.0023 * (tmean + 17.8) * np.sqrt(np.maximum(tmax - tmin, 0)) * 0.408 * ra, 0.0)
