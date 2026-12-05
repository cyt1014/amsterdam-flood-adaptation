"""Draw the opening SVI map and export the shared dashboard map settings."""

from pathlib import Path
import json
import sys

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from svi_map_style import (
    BOUNDARY, INDICATOR_FIELDS, NO_DATA, PURPLES, SVI_BOUNDARY, SVI_CLASSES, SVI_COLORS, map_scale,
)


WEBSITE = Path(__file__).resolve().parents[1]
SOURCE = WEBSITE / "analysis/data/social_vulnerability/processed_v2/buurt_social_vulnerability.gpkg"
OUTPUT = WEBSITE / "outputs/vulnerability/svi-classes.svg"
# Keep the Chapter 02 opening-map slot dimensions.
FIGURE_SIZE = (3020 / 300, 1590 / 300)


def print_dashboard_data():
    # Keep the GeoPackage's projected coordinates for Vega's planar map.
    neighborhoods = gpd.read_file(SOURCE, columns=["buurtcode", "svi", "svi_class", *INDICATOR_FIELDS])
    if neighborhoods.crs.to_epsg() != 28992:
        raise ValueError("Expected EPSG:28992 for the SVI opening map")
    print(json.dumps({
        "style": {
            "colors": PURPLES,
            "noData": NO_DATA,
            "scales": {field: map_scale(neighborhoods[field]) for field in INDICATOR_FIELDS},
            "sviClasses": {"labels": SVI_CLASSES, "colors": SVI_COLORS, "boundary": SVI_BOUNDARY},
            "boundary": BOUNDARY,
            "bounds": neighborhoods.total_bounds.tolist(),
        },
        "features": list(neighborhoods.iterfeatures(drop_id=True)),
    }, separators=(",", ":"), allow_nan=False))


def main():
    neighborhoods = gpd.read_file(SOURCE, columns=["svi_class"])
    class_colors = dict(zip(SVI_CLASSES, SVI_COLORS))
    fill = neighborhoods["svi_class"].map(class_colors)
    if fill.isna().any():
        raise ValueError("Unexpected classes in the saved SVI results")
    with matplotlib.rc_context({"font.family": "sans-serif", "svg.fonttype": "none", "svg.hashsalt": "amsterdam-svi-opening"}):
        figure = plt.figure(figsize=FIGURE_SIZE, dpi=300, facecolor="white")
        try:
            map_axes = figure.add_axes((0.075, 0.04, 0.74, 0.93))
            neighborhoods.plot(ax=map_axes, color=fill, **SVI_BOUNDARY)
            left, bottom, right, top = neighborhoods.total_bounds
            map_axes.set(xlim=(left, right), ylim=(bottom, top), aspect="equal")
            map_axes.set_axis_off()

            handles = [Patch(facecolor=color, label=label, **SVI_BOUNDARY) for label, color in class_colors.items()]
            figure.legend(
                handles=handles, loc="center left", bbox_to_anchor=(0.82, 0.505),
                borderaxespad=0, frameon=False, fontsize=10, labelspacing=0.75, handlelength=1.25,
            )
            figure.savefig(OUTPUT, format="svg", facecolor="white", metadata={"Date": None})
        finally:
            plt.close(figure)


if __name__ == "__main__":
    if sys.argv[1:] == ["--dashboard-data"]:
        print_dashboard_data()
    else:
        main()
