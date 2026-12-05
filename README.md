# Amsterdam Flood Adaptation

## Project Overview

This MUSA 5500 final project examines pluvial flood hazard, building exposure,
social vulnerability, and differentiated adaptation priorities across 517
non-water CBS 2025 neighborhoods in Amsterdam, including Weesp. The modeled
rainfall scenario is 70 mm in one hour. The results support neighborhood-level screening. Estimating flood loss, indoor damage,
annual probability or the number of residents directly exposed requires additional evidence.

Authors: Victoria Zeng and Johnny Chen, University of Pennsylvania, 2026.

## Live Website URL

[Amsterdam Flood Adaptation](https://cyt1014.github.io/amsterdam-flood-adaptation/)

[GitHub repository](https://github.com/cyt1014/amsterdam-flood-adaptation)

## Repository Structure

```text
.
├── _quarto.yml                      # Existing six-page website configuration
├── *.qmd, styles.css                # Website source and existing visual design
├── outputs/                        # Figures and interactive website resources
├── licenses/                       # Data attribution and third-party notices
├── tools/                          # Website resource export helpers
├── requirements.txt                # Versions in the tested Python environment
├── analysis/
│   ├── Amsterdam_python-selected/
│   │   ├── 01_flood_hazard_analysis.ipynb
│   │   └── data/{raw,processed}/
│   ├── 02_building_exposure_analysis.ipynb
│   ├── 03_social_vulnerability_analysis_v2.ipynb
│   ├── 04_integrated_assessment_v2.ipynb
│   ├── data/                       # CBS, BAG, FCAB, social inputs and final outputs
│   ├── archives/bag/               # Two lossless archive parts of the BAG snapshot
│   ├── raster_download_manifest.json
│   ├── restore_data.py
│   ├── run_notebooks.py
│   └── verify_delivery.py          # Independent data/site reconciliation
└── delivery_review/                # Execution, consistency and delivery evidence
```

`analysis/` is the authoritative submitted analysis tree. Historical `_Bad`,
test notebooks, old handoff packages and backup ZIPs remain outside this Git
repository. They are not required for reproduction. `docs/` and `.quarto/`
are local render outputs and are excluded from source control.

## Data Sources and Attribution

| Material | Source and vintage | Attribution / terms |
|---|---|---|
| Pluvial water depth | Nelen & Schuurmans / Climate Impact Atlas, 2026, 70 mm / 1 h, 0.5 m cells | Klimaateffectatlas, 2026; CC BY 4.0 |
| FCAB building exposure | CAS / Climate Impact Atlas, layer `nl_fcab_omgevingsscore_wateroverlast_v20260806` | Klimaateffectatlas, 2026; CC BY 4.0 |
| BAG footprints and attributes | Kadaster via PDOK; November 30, 2026 snapshot | Public Domain Mark 1.0 |
| Neighborhood boundaries and age statistics | CBS / Kadaster, 2025 | CBS / Kadaster; CC BY 4.0 |
| Poverty and supporting statistics | CBS income/wealth time series, preliminary 2024 poverty and 2023 comparison; March 2025 social assistance | Statistics Netherlands (CBS); retain attribution |

- [Pluvial model documentation](https://www.klimaateffectatlas.nl/nl/waterdiepte-bij-korte-extreme-regen)
- [Official pluvial / FCAB downloads](https://www.klimaateffectatlas.nl/nl/download-data-waterdiepte-bij-hevige-neerslag)
- [BAG API and license](https://api.pdok.nl/kadaster/bag/ogc/v2?f=json)
- [CBS 2025 boundaries and statistics](https://api.pdok.nl/cbs/wijken-en-buurten-2025/ogc/v1?f=json)
- [CBS income/wealth source spreadsheets](https://www.cbs.nl/nl-nl/dossier/nederland-regionaal/wijk-en-buurtstatistieken/tijdreeks-wijk-en-buurtcijfers)
- [Data availability details](delivery_review/DATA_AVAILABILITY.md)
- [Data attribution](licenses/DATA-SOURCES.md) and [software/font notices](licenses/THIRD-PARTY-NOTICES.txt)

The data directories retain source details, acquisition code and quality checks.
Archived provenance uses paths relative to the original project layout and may
refer to local input caches. The [submission manifest](delivery_review/submission_manifest.csv)
lists the files supplied in this repository.

## Analysis Workflow

1. **Hazard:** mosaic 20 original tiles, mask to the study neighborhoods, and
   calculate valid-depth statistics and flooded-area shares at 10, 20 and 30 cm.
   Area shares use the full EPSG:28992 neighborhood polygon area; valid-raster
   coverage is reported separately. FHI averages min–max normalized median
   depth, area at ≥10 cm and area at ≥30 cm. Sensitivity scenarios use equal
   weights or 60/20/20 weights emphasizing each indicator.
2. **Exposure:** link official FCAB classes to existing BAG buildings with at
   least one occupancy unit. Assign each building to its largest positive
   footprint overlap. Confirmed high exposure uses the 20–30 cm and >30 cm
   classes divided by all eligible buildings. Unknown and unmatched scores
   remain in the denominator. Upper bounds are missing-score scenarios.
3. **Vulnerability:** min–max normalize the 65+, under-15 and poverty shares in
   the 428 complete neighborhoods; weight them 25/25/50. Five right-closed
   quintile classes retain the original High / Very High definitions.
4. **Integration:** take P80 cutoffs for FHI and confirmed exposure among the
   512 neighborhoods with both measures available. Include equality at each
   cutoff. Cross their four physical groups with the five saved SVI classes.
   High or Very High SVI with both physical indicators high gives Integrated
   Priority; exposure alone gives Exposure-based Priority Only; hazard alone
   gives Hazard-based Priority Only. Otherwise use Other Assessed or
   Incomplete Assessment. The final classification is Section 10 of Notebook 04.

Supporting count/rate, historic-building and exposure/equity screens in
Notebook 04 Sections 4–9 are retained as exploratory context and do not
replace the final three-indicator classification.

## Notebook Execution Order

| Order | Notebook working directory | Notebook |
|---|---|---|
| 01 | `analysis/Amsterdam_python-selected/` | `01_flood_hazard_analysis.ipynb` |
| 02 | `analysis/` | `02_building_exposure_analysis.ipynb` |
| 03 | `analysis/` | `03_social_vulnerability_analysis_v2.ipynb` |
| 04 | `analysis/` | `04_integrated_assessment_v2.ipynb` |

01 exports `Amsterdam_python-selected/data/processed/flood_hazard_results.*`.
02 uses that CSV and exports exposure, building-age, physical groups and
full-precision P80 cutoffs to `data/building_exposure_v2/`. 03 exports SVI,
actual quintile edges and sensitivity results to
`data/social_vulnerability/processed_v2/`. 04 reads those results and exports
the final classification to `data/integrated_assessment_v2/integrated_adaptation.*`,
the physical-by-SVI matrix and `final_priority_neighborhoods.csv`.

## Dependencies and Reproduction Instructions

The actual execution environment and versions are recorded in
[`delivery_review/tested_environment.json`](delivery_review/tested_environment.json).
`requirements.txt` pins the relevant installed packages. A clean installation
of that environment has not been tested; platform-specific GIS binary
dependencies may require Conda / conda-forge. Use the recorded Python version
when reproducing exact outputs.

From the repository root, with the selected Python environment active:

```bash
python -m pip install -r requirements.txt
python -m ipykernel install --user --name python3 --display-name "Python 3 (project)"
python analysis/restore_data.py --rasters
python analysis/run_notebooks.py
python analysis/verify_delivery.py
```

The runner uses a fresh `python3` kernel for each notebook and sets its working
directory as listed above. Register `python3` in the intended project environment
before running. It saves actual outputs and stops at the first execution error.
`--start 2`, `--start 3` or `--start 4` resumes from that notebook using existing
upstream results. A full verification uses the default 01–04 sequence.

The original BAG GeoPackage is restored from the two archive parts and verified
byte-for-byte by SHA-256. `--rasters` downloads missing original tiles from the
explicit official URLs and verifies their saved hashes; already verified files
are reused. Allow several GB of free disk space and several minutes for the
full-resolution raster operations. Re-running notebooks replaces derived files
inside `analysis/`; preserve your own changes first.

Saved neighborhood outputs and executed notebooks are included for inspection
without downloading the large raster tiles. Exact re-acquisition from live BAG
or CBS services may produce changed data; use the archived snapshots for the
submitted analysis. The acquisition scripts are provenance and refresh tools,
not required steps for reproducing the frozen submission.

### Website Build

Install [Quarto](https://quarto.org/), then run `quarto render` from the repository
root. Only the existing six `.qmd` pages are rendered, to `docs/`. The current
figures and JavaScript resources are already included. Notebook execution does
not trigger a website export or deployment. Resource helpers in `tools/` are
optional; running them writes website resources and should be reviewed separately.
The optional JavaScript export helpers use Node.js (checked with v24.20.0) and
the bundled Vega libraries. Set `SVI_PYTHON` to the Python executable in the GIS
environment when invoking `tools/export-figures.mjs`.

GitHub Pages serves the rendered site from the root of the `gh-pages` branch.
This branch contains the source code and files needed to reproduce the study.

## Data Availability and Limitations

The repository includes CBS source XLSX files, selected GIS inputs, the exact
compressed BAG snapshot, FCAB scores, analysis code, processed CSV/GIS outputs,
the four executed notebooks, and website source/resources. Large original
pluvial tiles are represented by exact URLs, byte counts and SHA-256 hashes;
the merged and masked rasters are regenerated by 01. No Git LFS storage or
external upload is required by this delivery arrangement.

Legacy LIWO river/coastal flood rasters and the old 70 mm / 2 h raster are not
inputs to this final 70 mm / 1 h pluvial study and are not submitted. National
metadata databases, raw footprint request duplicates, caches and historical
packages are omitted; retained snapshots contain the required analysis inputs.

Raster NoData is not assumed safe or dry. SVI mixes January 2025 age shares
with preliminary 2024 poverty on 2025 boundaries. Published zeros, missing
values and disclosure codes are treated separately. Neighborhood populations
are not counts of flooded residents. Small building stocks and unknown FCAB
scores constrain interpretation. See the website and notebooks for detail.

## Course Submission

This repository and the live website are the final project release for MUSA 5500.
The [pre-release review](delivery_review/FINAL_DELIVERY_REVIEW_ZH.md) documents
notebook execution and the reconciliation of the analysis with the website.
Course submission through Canvas is a separate step.
