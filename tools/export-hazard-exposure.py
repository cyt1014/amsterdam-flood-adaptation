"""Export the existing flood hazard and building exposure comparison."""

import json
from pathlib import Path

import geopandas as gpd
import numpy as np


WEBSITE = Path(__file__).resolve().parents[1]
SOURCE = WEBSITE / "analysis/data/integrated_assessment_v2/buurt_integrated_assessment.gpkg"
OUTPUT = WEBSITE / "outputs/exposure/hazard-exposure-data.js"
PALETTE = {
    "High Hazard Only": "#3978D4",
    "High Exposure Only": "#D95F32",
    "High Hazard and Exposure": "#39266F",
    "Other Assessed": "#E6E8EB",
    "Incomplete Assessment": "#BDBDBD",
}


def main():
    fields = ["buurtcode", "buurtnaam", "flood_hazard_index", "exposure_rate_lower", "exposure_available"]
    neighborhoods = gpd.read_file(SOURCE, columns=fields)
    if neighborhoods.crs.to_epsg() != 28992:
        raise ValueError("Expected EPSG:28992 for the comparison map")
    neighborhoods["exposure_rate_lower"] = neighborhoods.exposure_rate_lower.where(neighborhoods.exposure_available)
    indicators = neighborhoods[["flood_hazard_index", "exposure_rate_lower"]]
    pair = indicators.dropna()
    fhi_cutoff, exposure_cutoff = pair.quantile(0.8)
    original = WEBSITE / "outputs/priority/physical-dashboard-data.js"
    physical = json.loads(original.read_text(encoding="utf-8").split(" = ", 1)[1].strip().removesuffix(";"))
    if exposure_cutoff != physical["thresholds"]["rate"]:
        raise ValueError("Comparison exposure cutoff differs from the physical assessment")
    complete = indicators.notna().all(axis=1)
    high_hazard = neighborhoods.flood_hazard_index.ge(fhi_cutoff)
    high_exposure = neighborhoods.exposure_rate_lower.ge(exposure_cutoff)
    neighborhoods["category"] = np.select(
        [~complete, high_hazard & high_exposure, high_hazard, high_exposure],
        ["Incomplete Assessment", "High Hazard and Exposure", "High Hazard Only", "High Exposure Only"],
        default="Other Assessed",
    )
    counts = neighborhoods.category.value_counts()
    dashboard = {
        "thresholds": {"hazard": fhi_cutoff, "exposure": exposure_cutoff},
        "bounds": neighborhoods.total_bounds.tolist(),
        "colors": PALETTE,
        "summary": {
            "sampleSize": len(pair),
            "pearson": pair.corr(method="pearson").iloc[0, 1],
            "spearman": pair.corr(method="spearman").iloc[0, 1],
            "both": int(counts.get("High Hazard and Exposure", 0)),
        },
        "neighborhoods": [
            {**feature["properties"], "geometry": feature["geometry"]}
            for feature in neighborhoods.iterfeatures(drop_id=True)
        ],
    }
    payload = json.dumps(dashboard, separators=(",", ":"), allow_nan=False)
    OUTPUT.write_text(f"const hazardExposureData = {payload};\n", encoding="utf-8")


if __name__ == "__main__":
    main()
