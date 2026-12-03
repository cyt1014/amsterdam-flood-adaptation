"""Shared styles for Chapter 03's continuous indicator and classified SVI maps."""

import numpy as np
from matplotlib.cm import ScalarMappable
from matplotlib.colors import LinearSegmentedColormap, Normalize, to_rgb
from matplotlib.ticker import FuncFormatter


INDICATOR_FIELDS = ["elderly_pct", "children_pct", "poverty_2024_pct"]
PURPLES = ["#fcfbfd", "#efedf5", "#dadaeb", "#bcbddc", "#9e9ac8", "#807dba", "#6a51a3", "#54278f", "#3f007d"]
NO_DATA = "#BDBDBD"
BOUNDARY = {"edgecolor": "#b3aab9", "linewidth": 0.16}
SVI_BOUNDARY = {"edgecolor": "#8f819c", "linewidth": 0.27}
SVI_CLASSES = ["Very Low", "Low", "Medium", "High", "Very High", "Insufficient Data"]
SVI_COLORS = ["#F5F0FA", "#D8BFE8", "#AB80D1", "#7950B2", "#481580", "#E5E5E5"]


def map_scale(values):
    # Use the unrounded percentile as the display limit.
    cap = float(values.quantile(0.95))
    step = 3 if cap < 15 else 5
    # Leave room for the longer endpoint label on each of the three map panels.
    ticks = [tick for tick in range(0, int(np.ceil(cap * 0.85)), step)]
    return {
        "domain": np.linspace(0, cap, len(PURPLES)).tolist(),
        "ticks": [*ticks, cap],
        "capLabel": f"≥{cap:g}%",
    }


def indicator_tick_formatter(scale):
    cap = scale["domain"][-1]
    return FuncFormatter(lambda value, _: scale["capLabel"] if value == cap else f"{value:g}%")


def draw_map(ax, neighborhoods, field, legend):
    values = neighborhoods[field]
    scale = map_scale(values)
    positions = scale["domain"]
    rgb_stops = np.round(np.array([to_rgb(color) for color in PURPLES]) * 255)
    observed = values.notna()
    # Match Vega's interpolated sRGB channels and rounding for each observed value.
    rgb = np.column_stack([np.interp(values[observed], positions, channel) for channel in rgb_stops.T])
    colors = np.full(len(values), NO_DATA, dtype="<U7")
    colors[observed.to_numpy()] = [
        "#" + "".join(f"{channel:02x}" for channel in color)
        for color in np.floor(rgb + 0.5).astype(int)
    ]
    neighborhoods.plot(ax=ax, color=colors, **BOUNDARY)
    left, bottom, right, top = neighborhoods.total_bounds
    ax.set(xlim=(left, right), ylim=(bottom, top), aspect="equal")
    ax.set_axis_off()

    norm = Normalize(positions[0], positions[-1], clip=True)
    cmap = LinearSegmentedColormap.from_list("Chapter 03 purple", PURPLES, N=256)
    key = ax.figure.colorbar(
        ScalarMappable(norm=norm, cmap=cmap), cax=legend,
        orientation="horizontal", ticks=scale["ticks"], format=indicator_tick_formatter(scale),
    )
    key.ax.tick_params(labelsize=9, length=3, pad=3)
    key.outline.set_linewidth(0.5)
