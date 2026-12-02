"""Write data/metadata/data_manifest.csv - machine-readable provenance for every dataset
(downloaded, retained, rejected). Sizes are computed from the files on disk.
Usage: python preprocessing/write_manifest.py
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DATA, EXTERNAL, RAW_SNAPSHOT  # noqa: E402

META = DATA / "metadata"


def size(paths):
    tot = 0
    for p in paths:
        p = Path(p)
        if p.is_dir():
            tot += sum(f.stat().st_size for f in p.rglob("*") if f.is_file())
        elif p.exists():
            tot += p.stat().st_size
    return round(tot / 1e6, 2)


def dl_date(prefix):
    m = pd.read_csv(EXTERNAL / "MANIFEST.csv")
    m = m[m.path.str.startswith(prefix)]
    return m.retrieved_utc.max()[:10] if len(m) else ""


E = EXTERNAL
ROWS = [
    # name, org, url, date, geography, period, resolution, variables, license, model_usage, data_type, status, paths, notes
    ("IMD 0.25 deg gridded daily rainfall", "India Meteorological Department, Pune",
     "https://imdpune.gov.in/cmpg/Griddata/Rainfall_25_Bin.html (POST rainfall.php)", dl_date("imd/rain"),
     "India land (all 11 Vidarbha districts, 12-36 cells each)", "1951-2025", "0.25 deg x 0.25 deg, daily",
     "rainfall (mm/day)", "Free download for research from IMD; cite Pai et al. (2014) MAUSAM 65(1)",
     "M1 features, M2 target, M3 target+features, M4 forcing, integration scenarios", "observed (gauge-interpolated)",
     "downloaded", [E / "imd/rain", RAW_SNAPSHOT / "Model3/rain"],
     "1978-2023 existed locally; official 2023 re-download is byte-identical; 1951-1977, 2024-2025 downloaded"),
    ("IMD 1.0 deg gridded daily max/min temperature", "India Meteorological Department, Pune",
     "https://imdpune.gov.in/cmpg/Griddata/ (POST maxtemp.php / mintemp.php)", dl_date("imd/tm"),
     "India land", "1951-2025", "1 deg x 1 deg, daily", "Tmax, Tmin (deg C)", "Free download for research from IMD",
     "QC cross-check of NASA POWER temperature used by M1/M3/M4", "observed (gauge-interpolated)", "downloaded",
     [E / "imd/tmax", E / "imd/tmin"], "not a model input; independent check of the reanalysis temperatures"),
    ("NASA POWER daily agroclimatology", "NASA Langley Research Center (POWER project)",
     "https://power.larc.nasa.gov/api/temporal/daily/point", dl_date("nasa_power"),
     "26 MERRA-2 grid points inside the 11 district polygons", "1981-01-01 to 2026-09-20",
     "0.5 x 0.625 deg (met), ~1 deg (solar), daily",
     "T2M_MAX/MIN, T2M, T2MDEW, RH2M, WS2M, PS, ALLSKY/CLRSKY_SFC_SW_DWN, PRECTOTCORR, GWETROOT/TOP/PROF",
     "Free, no key; NASA acknowledgement requested",
     "FAO-56 ET0 (M4, M1), weather features (M3, M1), GWETROOT for simulator validation, 2026 rain proxy",
     "reanalysis (MERRA-2) + satellite-derived (CERES)", "downloaded", [E / "nasa_power"],
     "radiation missing 1981-83 (Hargreaves fallback); PRECTOTCORR only used after quantile mapping to IMD"),
    ("NOAA CPC Oceanic Nino Index", "NOAA Climate Prediction Center",
     "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt", dl_date("noaa_cpc/oni"), "Nino-3.4 region",
     "1950 - JJA 2026", "3-month running mean", "ONI (deg C anomaly)", "US Government public domain",
     "M2 (ENSO state, Tier-A target, diagnostic), M1 ablation", "derived from observed SST (ERSSTv5)", "downloaded",
     [E / "noaa_cpc/oni.ascii.txt"], "replaces Dataset/Model2/noaa_oni_1978_2023.csv (514/552 values differed)"),
    ("NOAA CPC monthly Nino indices (ERSSTv5, 1991-2020 base)", "NOAA Climate Prediction Center",
     "https://www.cpc.ncep.noaa.gov/data/indices/ersst5.nino.mth.91-20.ascii", dl_date("noaa_cpc/ersst"),
     "Nino regions", "1950-01 to 2026-06", "monthly", "Nino-3.4 SST and anomaly", "US Government public domain",
     "M2 predictors (publication-lag aware), M3 predictor", "derived from observed SST", "downloaded",
     [E / "noaa_cpc/ersst5.nino.mth.91-20.ascii"], ""),
    ("NOAA PSL Dipole Mode Index (HadISST1.1)", "NOAA Physical Sciences Laboratory / Met Office Hadley Centre",
     "https://psl.noaa.gov/gcos_wgsp/Timeseries/Data/dmi.had.long.data", dl_date("noaa_psl/dmi"),
     "Tropical Indian Ocean", "1870-01 to 2026-05", "monthly", "DMI (deg C)",
     "Freely available; cite PSL and HadISST (check HadISST licence)", "M2 predictors, M1 ablation",
     "derived from observed SST", "downloaded (retained existing file verified identical)",
     [E / "noaa_psl/dmi.had.long.data"], "Dataset/Model2/iod_dmi_monthly.csv matches exactly"),
    ("NOAA PSL OLR MJO Index (OMI)", "NOAA Physical Sciences Laboratory", "https://psl.noaa.gov/mjo/mjoindex/omi.1x.txt",
     dl_date("noaa_psl/omi"), "Tropics", "1991-01-01 to 2026-06-24", "daily", "OMI PC1, PC2, amplitude",
     "US Government public domain", "M3 predictors", "derived from satellite OLR", "downloaded",
     [E / "noaa_psl/omi.1x.txt"], "file starts 1991, which sets the M3 training start"),
    ("ICRISAT District Level Database - APY, unapportioned", "ICRISAT", "http://data.icrisat.org/dldAPI/unapportioned/area-production-yield",
     dl_date("icrisat_dld/unapportioned"), "present-day districts (all 11 Vidarbha)", "1990-2019", "district, annual",
     "area (000 ha), production (000 t; cotton lint), yield (kg/ha) by crop", "Open portal; cite ICRISAT DLD (check terms)",
     "M1 target (yield anomaly), feasibility, trend yield levels", "official statistics (observed, reported)",
     "downloaded", [E / "icrisat_dld/unapportioned"], "primary crop outcome dataset"),
    ("ICRISAT District Level Database - APY, apportioned", "ICRISAT", "http://data.icrisat.org/dldAPI/apportioned/area-production-yield",
     dl_date("icrisat_dld/area"), "1966 district boundaries (8 Vidarbha parents)", "1966-2017", "district, annual",
     "area, production, yield", "Open portal; cite ICRISAT DLD", "audit only (year convention, long-run crop shares)",
     "official statistics", "downloaded", [E / "icrisat_dld/area-production-yield.json"],
     "crosswalk: Washim->Akola, Gondia->Bhandara, Gadchiroli->Chandrapur (config.DLD_PARENT)"),
    ("ICRISAT DLD crop-wise irrigated area", "ICRISAT", "http://data.icrisat.org/dldAPI/apportioned/cropwise-irrigated-area",
     dl_date("icrisat_dld/cropwise"), "8 parent districts", "1966-2020 (Vidarbha values end 2008)", "district, annual",
     "irrigated area by crop", "Open portal", "evaluated, NOT used (no soybean column, ends 2008)", "official statistics",
     "downloaded - rejected for modelling", [E / "icrisat_dld/cropwise-irrigated-area.json"], ""),
    ("ICRISAT DLD source-wise irrigated area", "ICRISAT", "http://data.icrisat.org/dldAPI/apportioned/sourcewise-irrigated-area",
     dl_date("icrisat_dld/sourcewise"), "8 parent districts", "1966-2020", "district, annual", "irrigated area by source",
     "Open portal", "evaluated, NOT used (not crop-specific; Maharashtra sources merged)", "official statistics",
     "downloaded - rejected for modelling", [E / "icrisat_dld/sourcewise-irrigated-area.json"], ""),
    ("ICRISAT DLD farm harvest prices", "ICRISAT", "http://data.icrisat.org/dldAPI/apportioned/farm-harvest-prices",
     dl_date("icrisat_dld/farm"), "8 parent districts", "1966-2016", "district, annual", "harvest prices (Rs/quintal)",
     "Open portal", "evaluated, NOT used (no soybean; cotton missing for Maharashtra after 1973) - MSP used instead",
     "official statistics", "downloaded - rejected for modelling", [E / "icrisat_dld/farm-harvest-prices.json"], ""),
    ("geoBoundaries India ADM2 (districts)", "geoBoundaries (William & Mary geoLab); source lgdirectory.gov.in",
     "https://www.geoboundaries.org/api/current/gbOpen/IND/ADM2/", dl_date("geoboundaries"), "India districts (2021)",
     "boundary year 2021", "vector (simplified)", "district polygons", "ODbL 1.0",
     "polygon weighting of IMD rain/temp, POWER point selection, HWSD soil aggregation", "administrative boundaries",
     "downloaded", [E / "geoboundaries"], "Buldhana='Buldana', Gondia='Gondiya' in source (config.GEOB_NAME)"),
    ("FAO/IIASA Harmonized World Soil Database v2.0", "FAO / IIASA (with ISRIC, JRC, CAS)",
     "https://s3.eu-west-1.amazonaws.com/data.gaezdev.aws.fao.org/HWSD/HWSD2_RASTER.zip ; HWSD2_DB.zip",
     dl_date("fao_hwsd2"), "global; 15 mapping units in Vidarbha", "static", "30 arc-second raster + layer database",
     "sand, clay, OC, bulk density, pH, AWC class, WRB/FAO90 soil units by layer to 200 cm",
     "FAO open data terms (check HWSD v2 terms of use)",
     "M4 soil classes and Saxton-Rawls FC/WP, district soil features for M1, default farmer soil class",
     "compiled soil survey database (observed profiles, harmonised)", "downloaded",
     [E / "fao_hwsd2"], "substitute for SoilGrids 2.0, which was unreachable from this network"),
    ("FAO-56 Crop Evapotranspiration (web edition) Tables 11, 12, 22", "FAO", "https://www.fao.org/4/x0490e/x0490e0b.htm ; x0490e0e.htm",
     "2026-09-28", "generic", "publication 1998", "crop-level parameters", "Kc ini/mid/end, stage lengths, root depth, p",
     "FAO publication", "M4 simulator crop parameters (preprocessing/crop_params.py)", "published reference values",
     "downloaded", [E / "fao56"], "pigeonpea absent from FAO-56 -> flagged proxy"),
    ("CACP Minimum Support Prices, Kharif Marketing Season 2026-27", "Government of India, PIB release PRID 2260618 (13 May 2026)",
     "https://www.pib.gov.in/PressReleasePage.aspx?PRID=2260618", "2026-09-28", "India", "KMS 2026-27", "national",
     "MSP and projected A2+FL cost of production (Rs/quintal)", "Government of India press release",
     "integration objective (net return)", "official administered prices / cost projections", "downloaded",
     [E / "pib_msp"], "paddy->rice (0.67) and kapas->lint (0.34) conversions are assumptions"),
    # existing project files
    ("baseline_crop_features.csv (Kaggle Crop Recommendation)", "Kaggle (original source not identifiable)", "local file",
     "", "unknown", "unknown", "tabular", "N, P, K, temperature, humidity, pH, rainfall, label", "unknown",
     "Model 1 BASELINE only (generic RF classifier)", "unknown provenance, likely synthetic/augmented",
     "retained as baseline only", [RAW_SNAPSHOT / "Model1/baseline_crop_features.csv"], "22 crops x 100 rows, no soybean"),
    ("master_crop_climate_vidarbha.csv", "project file", "local file", "", "3 districts", "1981-2023", "annual",
     "rainfall, temperature, ONI summaries", "n/a", "none (rebuilt from raw)", "derived (single IMD cell)", "rejected",
     [RAW_SNAPSHOT / "Model1/master_crop_climate_vidarbha.csv"], "no crop data; single-cell artifact"),
    ("macro_climate_train.csv", "project file", "local file", "", "Vidarbha (3 districts)", "1978-2023", "annual",
     "ONI/DMI summaries, drought_label, dry_spell_risk_target", "n/a", "none", "derived; labels undocumented", "rejected",
     [RAW_SNAPSHOT / "Model2/macro_climate_train.csv"], "targets unreliable / deterministic"),
    ("noaa_oni_1978_2023.csv", "project file (NOAA-derived)", "local file", "", "Nino-3.4", "1978-2023", "3-month",
     "ONI", "n/a", "none (replaced by current CPC file)", "derived", "rejected", [RAW_SNAPSHOT / "Model2/noaa_oni_1978_2023.csv"],
     "outdated vintage"),
    ("nasa_power_weather_vidarbha_1981_2023.csv", "project file (NASA POWER)", "local file", "", "3 points", "1981-2023",
     "daily", "Tmax, Tmin, RH, radiation", "NASA POWER", "none (replaced by 26-point re-download incl. wind)",
     "reanalysis", "replaced", [RAW_SNAPSHOT / "Model3/nasa_power_weather_vidarbha_1981_2023.csv"], "no wind speed"),
    ("subseasonal_downscaler_train.csv", "project file", "local file", "", "3 districts", "1981-2023", "daily",
     "weather + forward targets", "n/a", "none", "derived", "rejected", [RAW_SNAPSHOT / "Model3/subseasonal_downscaler_train.csv"],
     "target leakage (window t..t+13), Nov->Jun joins"),
    ("synthetic_soil_water_balance.csv", "project file", "local file", "", "3 districts", "1981-2023", "daily",
     "simulated soil water", "n/a", "none (simulator rebuilt)", "simulated (invalid)", "rejected",
     [RAW_SNAPSHOT / "Model4/synthetic_soil_water_balance.csv"], "ET0 13.9 mm/day mean; 79% below wilting point"),
    ("vidarbha_soil_properties.csv", "project file", "local file", "", "3 districts", "static", "district",
     "clay, sand, BD, FC, PWP", "n/a", "none (replaced by HWSD v2)", "unknown provenance", "rejected",
     [RAW_SNAPSHOT / "Model4/vidarbha_soil_properties.csv"], "hand-rounded values"),
    # sources attempted but unavailable
    ("SoilGrids 2.0", "ISRIC", "https://rest.isric.org ; https://files.isric.org/soilgrids/", "", "global", "static", "250 m",
     "soil properties", "CC BY 4.0", "intended for M4 (replaced by HWSD v2)", "modelled", "unavailable (timeouts on REST, WCS, file server)",
     [], "tried 2026-09-28 several times"),
    ("ESA CCI Soil Moisture COMBINED", "ESA Climate Change Initiative (CEDA)", "https://dap.ceda.ac.uk/neodc/esacci/soil_moisture/",
     "", "global", "1978-2023", "0.25 deg daily", "surface soil moisture", "open, citation required",
     "intended for M4 validation", "satellite retrieval", "not downloaded (thousands of daily global files); MERRA-2 GWETROOT used instead",
     [], "reachable; deferred for size"),
    ("BoM RMM MJO index", "Bureau of Meteorology", "http://www.bom.gov.au/climate/mjo/graphics/rmm.74toRealtime.txt", "",
     "tropics", "1974-", "daily", "RMM1, RMM2", "BoM terms", "intended for M3 (OMI used instead)", "derived",
     "unavailable (HTTP 403 / empty response to scripted access)", [], ""),
    ("data.gov.in API (DES crop statistics)", "Government of India", "https://api.data.gov.in/", "", "India", "1997-",
     "district-season", "APY", "Government Open Data Licence - India", "intended to extend M1 beyond 2019",
     "official statistics", "unavailable (API timed out; needs key)", [], ""),
]


def main():
    META.mkdir(parents=True, exist_ok=True)
    cols = ["dataset_name", "source_organization", "source_url", "download_date", "geography", "time_period",
            "resolution", "variables", "license", "model_usage", "data_type", "status", "size_mb", "notes"]
    out = []
    for r in ROWS:
        name, org, url, date, geo, period, res, var, lic, use, dtype, status, paths, notes = r
        out.append(dict(zip(cols, [name, org, url, date, geo, period, res, var, lic, use, dtype, status,
                                   size(paths), notes])))
    df = pd.DataFrame(out)
    df.to_csv(META / "data_manifest.csv", index=False)
    print(df.status.value_counts().to_string())
    print("total MB (downloaded):", df[df.status.str.startswith("downloaded")].size_mb.sum())


if __name__ == "__main__":
    main()
