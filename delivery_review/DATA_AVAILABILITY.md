# Data availability and large files

GitHub blocks regular Git files above 100 MiB and warns above 50 MiB
([official limits](https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github)).
The repository uses standard Git files.

| Material | Delivery | Reproduction |
|---|---|---|
| BAG snapshot, original 366.13 MiB GeoPackage | Two gzip stream parts, 40 MiB and 23.11 MiB; original restored file ignored | `python analysis/restore_data.py`; original SHA-256 in `analysis/archives/bag/manifest.json` |
| FCAB selected GeoPackage | Included directly, about 53.55 MiB (GitHub warning size, below hard limit) | Exact delivered snapshot; original acquisition code and license evidence included |
| 20 original 0.5 m pluvial tiles | Download manifest; raw TIFFs excluded from Git | `python analysis/restore_data.py --rasters`; explicit official URLs and per-file SHA-256 |
| Merged and masked pluvial rasters | Excluded generated files | Recreated by Notebook 01 |
| CBS boundaries, source XLSX, social study tables | Included directly | Original snapshots and acquisition scripts |
| Neighborhood CSV/GIS intermediate and final outputs | Included directly | Notebooks 01–04 |
| Legacy LIWO rasters / 70 mm per 2 h raster | Omitted | Outside the adopted 70 mm / 1 h analysis scope |
| National model metadata database and full technical downloads | Omitted | Official documentation URLs in provenance; not notebook inputs |
| Raw BAG/FCAB request duplicates and old packages | Omitted | Exact selected GIS snapshots retained; refreshed services may differ |

All 20 tile URLs were checked for successful HTTP status and matching stored
byte counts during this review; local original files were independently hashed.
This verifies present availability and local identity, not indefinite hosting.
Download code rejects changed content. A fresh full internet re-download of all
tiles was not necessary or performed.

The accompanying [data credits](../licenses/DATA-SOURCES.md) document
attribution and redistribution terms for the supplied inputs.
