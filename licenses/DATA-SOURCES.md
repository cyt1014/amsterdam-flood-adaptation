# Data sources, attribution and redistribution

The analysis uses public datasets and source snapshots. Dataset licenses do
not grant a license to unrelated third-party software or the authors' code.
No new blanket code license has been assigned during this delivery review.

- **BAG:** Kadaster / LV-BAG via PDOK, November 30, 2026 collection snapshot;
  Public Domain Mark 1.0. Evidence: [official API](https://api.pdok.nl/kadaster/bag/ogc/v2?f=json)
  and `analysis/data/bag/provenance.json`. The two compressed archive parts
  reconstruct the original GeoPackage exactly; no geometry or attribute changes.
- **Neighborhood boundaries / age statistics:** Statistics Netherlands (CBS)
  and Kadaster, 2025; CC BY 4.0. Evidence: [official API](https://api.pdok.nl/cbs/wijken-en-buurten-2025/ogc/v1?f=json).
  Original GIS files, metadata and acquisition script are in `analysis/data/cbs/`.
- **Poverty / social statistics:** Statistics Netherlands (CBS), income/wealth
  time series tables 2, 5 and 7, with original XLSX files and row/source references;
  [source page](https://www.cbs.nl/nl-nl/dossier/nederland-regionaal/wijk-en-buurtstatistieken/tijdreeks-wijk-en-buurtcijfers).
  Attribution: CBS. The original files are retained without editing; cleaned
  study tables and joins are project derivatives. CBS open-data reuse is subject
  to its [open data reuse and attribution terms](https://www.cbs.nl/en-gb/our-services/open-data/website-open-data).
- **Pluvial model and FCAB scores:** Climate Impact Atlas / Climate Adaptation
  Services; model by Nelen & Schuurmans. Required portal credit:
  **Klimaateffectatlas, 2026**, CC BY 4.0. Evidence: the
  [official download page](https://www.klimaateffectatlas.nl/nl/download-data-waterdiepte-bij-hevige-neerslag),
  archived `analysis/data/fcab/sources/license_evidence.json` license text and FCAB provenance.
  FCAB layer version is 20260806; raster URLs identify the precise 70 mm / 1 h
  objects used. Regional selections, joins, maps and indices are project derivatives.

CC BY 4.0: <https://creativecommons.org/licenses/by/4.0/>.
Public Domain Mark: <https://creativecommons.org/publicdomain/mark/1.0/>.

Original source code and provenance may refer to non-delivered national
metadata, diagnostic downloads or caches. These are not necessary inputs to the
four submitted notebooks. Technical documents are linked through their official
sources rather than re-licensed here. Third-party software and fonts retain
their existing notices in `THIRD-PARTY-NOTICES.txt`.
