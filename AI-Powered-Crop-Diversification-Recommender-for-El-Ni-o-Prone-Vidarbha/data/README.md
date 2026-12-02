# data/

| Folder | Contents | Rule |
|---|---|---|
| `raw/` | `MANIFEST_snapshot.csv`: SHA-256 of every original file in `../Dataset/` | The original files stay in `Dataset/` (1.1 GB, not duplicated) and are **never edited**. Verify integrity by re-running `preprocessing/audit_existing_data.py`, which regenerates the manifest |
| `external/` | Authoritative downloads (NOAA CPC/PSL, ICRISAT DLD, geoBoundaries, ...) | Written only by `preprocessing/fetch_*.py`; every file is logged in `external/MANIFEST.csv` (URL, UTC time, bytes, SHA-256) |
| `processed/` | Model-ready tables (Parquet) | Written only by pipeline scripts; reproducible from `raw/` + `external/` |

Provenance and licences: `reports/data_sources.md`. Audit findings: `reports/dataset_audit.md`.
