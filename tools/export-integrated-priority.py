"""Join the adopted Chapter 02 and 03 classes for the integrated priority page."""

from collections import Counter
from html import escape
import json
from pathlib import Path

import geopandas as gpd


WEB = Path(__file__).resolve().parents[1]
DATA = WEB / "analysis/data"
PHYSICAL_CLASSES = (
    "High Hazard and Exposure", "High Exposure Only", "High Hazard Only", "Neither High",
)
SVI_CLASSES = ("Very Low", "Low", "Medium", "High", "Very High")
PRIORITIES = {
    "integrated": "Integrated Priority",
    "exposure": "Exposure-based Priority Only",
    "hazard": "Hazard-based Priority Only",
    "other": "Other Assessed",
    "incomplete": "Incomplete Assessment",
}
PATHWAYS = dict(zip(PHYSICAL_CLASSES, PRIORITIES))
EXPECTED = {"integrated": 9, "exposure": 15, "hazard": 19, "other": 385, "incomplete": 89}


def indexed_fields(path, fields):
    table = gpd.read_file(path, columns=["buurtcode", *fields], ignore_geometry=True)
    if not table["buurtcode"].is_unique:
        raise ValueError(f"Duplicate neighborhood codes in {path.name}")
    return table.set_index("buurtcode")


def projected_path(geometry, bounds, scale):
    left, _, _, top = bounds
    polygons = geometry["coordinates"]
    if geometry["type"] == "Polygon":
        polygons = [polygons]
    return "".join(
        "M" + "L".join(f"{(x - left) * scale:.2f},{(top - y) * scale:.2f}" for x, y in ring) + "Z"
        for polygon in polygons for ring in polygon
    )


def matrix_html(matrix, incomplete, known_physical):
    rows = []
    for category in PHYSICAL_CLASSES:
        cells = []
        for svi in SVI_CLASSES:
            pathway = PATHWAYS[category]
            emphasis = f' class="matrix-{pathway}"' if pathway != "other" and svi in SVI_CLASSES[-2:] else ""
            cells.append(f"<td{emphasis}>{matrix[category, svi]}</td>")
        rows.append(f'      <tr><th scope="row">{escape(category)}</th>{"".join(cells)}</tr>')
    headings = "".join(f'<th scope="col">{escape(svi)}</th>' for svi in SVI_CLASSES)
    return f"""\x60\x60\x60{{=html}}
<figure class="integrated-matrix-figure">
  <table class="integrated-matrix caption-top table" data-quarto-disable-processing="true"
         aria-label="Physical flood impacts by Social Vulnerability Index class">
    <colgroup><col class="matrix-impact-column"></colgroup>
    <colgroup span="5"></colgroup>
    <thead>
      <tr><th scope="col" rowspan="2">Physical Flood Impact</th><th scope="colgroup" colspan="5">Social Vulnerability (SVI)</th></tr>
      <tr>{headings}</tr>
    </thead>
    <tbody>
{chr(10).join(rows)}
    </tbody>
  </table>
  <figcaption class="figure-caption">FIG. 04.01 — FLOOD IMPACT AND SOCIAL VULNERABILITY MATRIX</figcaption>
</figure>
<p class="integrated-matrix-note">{incomplete} neighborhoods lack a complete assessment. Of these, {known_physical} have a known physical flood-impact class. Available indicators for all {incomplete} remain accessible on the map.</p>
\x60\x60\x60
"""


def main():
    source = (WEB / "outputs/exposure/hazard-exposure-data.js").read_text(encoding="utf-8")
    physical = json.loads(source.split(" = ", 1)[1].strip().removesuffix(";"))
    thresholds = physical["thresholds"]
    svi = indexed_fields(DATA / "social_vulnerability/processed_v2/buurt_social_vulnerability.gpkg",
                         ["svi", "svi_class"])
    exposure = indexed_fields(DATA / "building_exposure_v2/buurt_building_exposure.gpkg",
                              ["high_exposure_count", "valid_count"])
    codes = [row["buurtcode"] for row in physical["neighborhoods"]]
    if len(codes) != len(set(codes)) or set(codes) != set(svi.index) or set(codes) != set(exposure.index):
        raise ValueError("The Chapter 02 and 03 neighborhood codes do not match")

    bounds = physical["bounds"]
    width = 1024
    scale = width / (bounds[2] - bounds[0])
    matrix, counts = Counter(), Counter()
    rows = []
    for source_row in physical["neighborhoods"]:
        code = source_row["buurtcode"]
        svi_row = svi.loc[code]
        level = svi_row["svi_class"] if svi_row["svi_class"] in SVI_CLASSES else None
        category = source_row["category"]
        if category == "Other Assessed":
            category = "Neither High"
        fhi, rate = source_row["flood_hazard_index"], source_row["exposure_rate_lower"]
        high_hazard = None if fhi is None else fhi >= thresholds["hazard"]
        high_exposure = None if rate is None else rate >= thresholds["exposure"]
        if category in PHYSICAL_CLASSES:
            expected = {
                (True, True): PHYSICAL_CLASSES[0], (False, True): PHYSICAL_CLASSES[1],
                (True, False): PHYSICAL_CLASSES[2], (False, False): PHYSICAL_CLASSES[3],
            }
            if expected.get((high_hazard, high_exposure)) != category:
                raise ValueError(f"Saved physical class disagrees with its established cutoffs for {code}")
        elif category != "Incomplete Assessment" or (fhi is not None and rate is not None):
            raise ValueError(f"Unexpected physical classification for {code}")
        else:
            category = None
        count_row = exposure.loc[code]
        if (rate is not None) != (count_row["valid_count"] > 0):
            raise ValueError(f"Exposure coverage disagrees for {code}")

        classification = "incomplete"
        if category is not None and level is not None:
            matrix[category, level] += 1
            classification = PATHWAYS[category] if level in SVI_CLASSES[-2:] else "other"
        counts[classification] += 1
        rows.append({
            "code": code, "name": source_row["buurtnaam"],
            "classification": classification, "physicalClass": category,
            "fhi": fhi, "exposureRate": rate,
            "exposedCount": int(count_row["high_exposure_count"]) if rate is not None else None,
            "svi": float(svi_row["svi"]) if level is not None else None, "sviClass": level,
            "highHazard": high_hazard, "highExposure": high_exposure,
            "path": projected_path(source_row["geometry"], bounds, scale),
        })

    if counts != EXPECTED or sum(matrix.values()) != 428:
        raise ValueError(f"Integrated results disagree with the adopted scenario: {counts}")
    known_physical = sum(row["classification"] == "incomplete" and row["physicalClass"] is not None for row in rows)
    dashboard = {
        "thresholds": thresholds, "labels": PRIORITIES, "counts": dict(counts),
        "viewBox": [0, 0, width, round((bounds[3] - bounds[1]) * scale, 2)],
        "neighborhoods": rows,
    }
    payload = json.dumps(dashboard, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    (WEB / "outputs/priority/integrated-priority-data.js").write_text(
        f"const integratedPriorityData = {payload};\n", encoding="utf-8"
    )
    (WEB / "_integrated-assessment-matrix.qmd").write_text(
        matrix_html(matrix, counts["incomplete"], known_physical), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
