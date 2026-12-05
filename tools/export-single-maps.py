"""Export neighborhood maps with a consistent map and colorbar layout.

The figure uses fixed map and colorbar positions. Individual maps supply
their own values, normalization range, palette and colorbar labels.
"""

import json
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.cm import ScalarMappable
from matplotlib.colors import LinearSegmentedColormap, Normalize


WEBSITE = Path(__file__).resolve().parents[1]
PALETTE = json.loads(Path(__file__).with_name("exposure-palette.json").read_text(encoding="utf-8"))
EXPOSURE_CMAP = LinearSegmentedColormap.from_list("OrRd", PALETTE["mapRamp"])
FIGURE_SIZE = (3020 / 300, 1590 / 300)
MAP_POSITION = (0.075, 0.04, 0.74, 0.93)
COLORBAR_POSITION = (0.882, 0.105, 0.018, 0.79)
BOUNDARY = {"edgecolor": "#a49b92", "linewidth": 0.28}


def export_neighborhood_map(
    neighborhoods, values, limits, ticks, label, output, *,
    cmap=EXPOSURE_CMAP, figure_size=FIGURE_SIZE, map_position=MAP_POSITION,
    colorbar_position=COLORBAR_POSITION, label_size=12,
):
    """Render a neighborhood map and a right-side colorbar at fixed positions."""
    figure = plt.figure(figsize=figure_size, dpi=300, facecolor="white")
    try:
        map_axes = figure.add_axes(map_position)
        colorbar_axes = figure.add_axes(colorbar_position)
        norm = Normalize(*limits)
        neighborhoods.assign(map_value=values).plot(
            ax=map_axes,
            column="map_value",
            cmap=cmap,
            norm=norm,
            missing_kwds={"color": PALETTE["noData"], **BOUNDARY},
            **BOUNDARY,
        )
        left, bottom, right, top = neighborhoods.total_bounds
        map_axes.set_xlim(left, right)
        map_axes.set_ylim(bottom, top)
        map_axes.set_aspect("equal")
        map_axes.set_axis_off()

        colorbar = figure.colorbar(
            ScalarMappable(norm=norm, cmap=cmap),
            cax=colorbar_axes,
            ticks=ticks,
        )
        colorbar.set_label(label, fontsize=label_size, labelpad=8)
        colorbar.ax.tick_params(labelsize=label_size, length=3, pad=3)
        colorbar.outline.set_linewidth(0.65)
        figure.savefig(output, format="svg", facecolor="white")
    finally:
        plt.close(figure)


def export_historic_buildings(output):
    source = WEBSITE / "analysis/data/building_exposure_v2/buurt_building_age.gpkg"
    neighborhoods = gpd.read_file(source)
    counts = neighborhoods["exposed_pre_1900"]
    export_neighborhood_map(
        neighborhoods,
        counts,
        (0, int(counts.max())),
        range(0, int(counts.max()) + 1, 50),
        "Highly Exposed Pre-1900 Buildings",
        output / "historic-buildings.svg",
        figure_size=(520 / 72, 330 / 72),
        map_position=(0.02, 0.05, 0.84, 0.90),
        colorbar_position=(0.875, 0.12, 0.022, 0.76),
        label_size=10,
    )


def main():
    source = WEBSITE / "analysis/data/building_exposure_v2/buurt_building_exposure.gpkg"
    neighborhoods = gpd.read_file(source)
    output = WEBSITE / "outputs/exposure"

    with matplotlib.rc_context({"font.family": "sans-serif", "svg.fonttype": "none", "svg.hashsalt": "amsterdam-single-maps"}):
        export_neighborhood_map(
            neighborhoods,
            neighborhoods["exposure_rate_lower"].where(neighborhoods["valid_count"] > 0),
            (0, 100),
            range(0, 101, 20),
            "High Exposure Rate (%)",
            output / "exposure-rate.svg",
        )
        counts = neighborhoods["high_exposure_count"]
        export_neighborhood_map(
            neighborhoods,
            counts,
            (0, int(counts.max())),
            range(0, int(counts.max()) + 1, 50),
            "Highly Exposed Buildings",
            output / "exposure-count.svg",
        )
        export_historic_buildings(output)


if __name__ == "__main__":
    main()
