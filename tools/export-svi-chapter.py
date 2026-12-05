"""Draw Chapter 03 figures from the saved neighborhood results."""

from pathlib import Path

import geopandas as gpd
import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
from svi_map_style import NO_DATA, draw_map, indicator_tick_formatter, map_scale


WEB = Path(__file__).resolve().parents[1]
DATA = WEB / "analysis/data/social_vulnerability/processed_v2/buurt_social_vulnerability.gpkg"
OUTPUT = WEB / "outputs/vulnerability"
PURPLE = "#7561A6"
DARK_PURPLE = "#54278F"
BOUNDARY = {"edgecolor": "#9F99A5", "linewidth": 0.25}
INDICATORS = {
    "elderly_pct": "age-65",
    "children_pct": "under-15",
    "poverty_2024_pct": "poverty",
}
WEIGHT_SCENARIOS = {
    "Baseline": (0.25, 0.25, 0.50),
    "Equal Weight": (1 / 3, 1 / 3, 1 / 3),
    "Demographic-focused": (0.35, 0.35, 0.30),
    "Economic-focused": (0.15, 0.15, 0.70),
}
NORMALIZED = ["elderly_pct_norm", "children_pct_norm", "poverty_2024_pct_norm"]



def save(figure, name):
    figure.savefig(OUTPUT / f"{name}.svg", facecolor="white", metadata={"Date": None})
    plt.close(figure)


def fit_map(ax, neighborhoods):
    left, bottom, right, top = neighborhoods.total_bounds
    ax.set(xlim=(left, right), ylim=(bottom, top), aspect="equal")
    ax.set_axis_off()


def draw_indicators(neighborhoods):
    bin_width = 2.5
    histograms = {}
    for field in INDICATORS:
        values = neighborhoods[field].dropna()
        scale = map_scale(values)
        minimum, cap = scale["domain"][0], scale["domain"][-1]
        bins = np.append(np.arange(minimum, cap, bin_width), cap)
        # Clip only the plotting values so the final bin counts the full upper tail.
        counts, _ = np.histogram(values.clip(upper=cap), bins=bins)
        histograms[field] = (scale, bins, counts)

    tallest_bin = max(counts.max() for _, _, counts in histograms.values())
    count_max = max(200, int(np.ceil(tallest_bin / 50) * 50))

    panel_height = 3.15
    colorbar_gap = 0.18
    height = panel_height + colorbar_gap
    panel_fraction = panel_height / height

    for field, name in INDICATORS.items():
        figure = plt.figure(figsize=(4.3, height))
        # Keep the map and the colorbar the same size and add space between them.
        ax = figure.add_axes((0.015, 1 - 0.87 * panel_fraction, 0.97, 0.855 * panel_fraction))
        legend = figure.add_axes((0.12, 0.085 * panel_fraction, 0.76, 0.04 * panel_fraction))
        draw_map(ax, neighborhoods, field, legend)
        save(figure, f"map-{name}")

        figure, ax = plt.subplots(figsize=(4.3, 2.55), layout="constrained")
        scale, bins, counts = histograms[field]
        colors = [PURPLE] * (len(counts) - 1) + [DARK_PURPLE]
        ax.bar(bins[:-1], counts, width=np.diff(bins), align="edge", color=colors, edgecolor="white")
        ax.set(xlabel="Population share (%)", ylabel="Neighborhoods",
               xlim=(bins[0], bins[-1]), ylim=(0, count_max),
               xticks=scale["ticks"], yticks=range(0, count_max + 1, 50))
        ax.xaxis.set_major_formatter(indicator_tick_formatter(scale))
        ax.tick_params(axis="x", labelsize=9)
        ax.set_axisbelow(True)
        ax.grid(axis="y", color="#E9E4EF")
        ax.spines[["top", "right"]].set_visible(False)
        save(figure, f"hist-{name}")


def validate_top15(neighborhoods):
    saved = pd.read_csv(DATA.with_name("weight_sensitivity_community.csv"))
    published = pd.read_csv(DATA.with_name("weight_sensitivity.csv")).set_index("scenario")
    assessed = neighborhoods.loc[neighborhoods.svi.notna()].set_index("buurtcode")
    top15 = {}
    for scenario, weights in WEIGHT_SCENARIOS.items():
        rows = saved.loc[saved.scenario.eq(scenario)].dropna(subset=["scenario_svi"])
        scores = rows.set_index("buurtcode").scenario_svi
        if len(scores) != len(assessed) or set(scores.index) != set(assessed.index):
            raise ValueError(f"Unexpected scored sample for {scenario}")
        np.testing.assert_allclose(scores, assessed.loc[scores.index, NORMALIZED].to_numpy() @ weights)
        # Use the notebook's fixed-size list and its neighborhood-code tie break.
        ranked = rows.sort_values(["scenario_svi", "buurtcode"], ascending=[False, True])
        top15[scenario] = set(ranked.head(15).buurtcode)
        if len(top15[scenario] & top15["Baseline"]) != published.at[scenario, "top15_overlap"]:
            raise ValueError(f"Top 15 overlap disagrees with the notebook for {scenario}")

    appearances = pd.Series([code for codes in top15.values() for code in codes]).value_counts()
    print("Top 15 appearances:", appearances.value_counts().sort_index().to_dict())
    print("Top 15 under all four weights:", assessed.loc[appearances[appearances.eq(4)].index, "buurtnaam"].tolist())
    return neighborhoods.buurtcode.map(appearances).fillna(0).where(neighborhoods.svi.notna())


def draw_weights():
    figure = plt.figure(figsize=(5.5, 3.7))
    ax = figure.add_axes((0.12, 0.26, 0.85, 0.68))
    labels = ["Baseline", "Equal weights", "Demographic\nfocus", "Economic\nfocus"]
    colors = ["#DECFEA", "#A182C3", "#54278F"]
    bottom = np.zeros(len(labels))
    for values, color, label in zip(
        zip(*WEIGHT_SCENARIOS.values()), colors, ["Age 65+", "Under 15", "Poverty"],
    ):
        heights = np.array(values) * 100
        bars = ax.bar(labels, heights, bottom=bottom, color=color, width=0.65, label=label)
        ax.bar_label(
            bars,
            labels=["33.3%" if abs(height - 100 / 3) < 0.001 else f"{height:.0f}%" for height in heights],
            label_type="center",
            color="#FFFFFF" if color == colors[2] else "#30213B",
            fontsize=10,
        )
        bottom += heights
    ax.set(ylim=(0, 100), ylabel="Indicator weight (%)")
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#E9E4EF")
    ax.spines[["top", "right"]].set_visible(False)
    figure.legend(loc="lower center", ncols=3, frameon=False, bbox_to_anchor=(0.53, 0.035))
    save(figure, "svi-weights")


def draw_top15(neighborhoods, appearances):
    figure = plt.figure(figsize=(5.5, 3.7))
    ax = figure.add_axes((0.02, 0.24, 0.96, 0.74))
    colors = ["#F1EDF6", "#D9CBEA", "#B79BCF", "#8463AE", "#30054D"]
    neighborhoods.assign(appearances=appearances).plot(
        ax=ax, column="appearances", categorical=True, categories=[0, 1, 2, 3, 4],
        cmap=ListedColormap(colors), missing_kwds={"color": NO_DATA, **BOUNDARY}, **BOUNDARY,
    )
    fit_map(ax, neighborhoods)

    names = ["0", "1", "2", "3", "4", "No SVI"]
    legend = [Patch(facecolor=color, label=label, **BOUNDARY) for color, label in zip([*colors, NO_DATA], names)]
    figure.legend(
        handles=legend, title="Number of Top 15 appearances",
        loc="lower center", bbox_to_anchor=(0.5, 0.035), ncols=len(names), frameon=False,
        fontsize=9, title_fontsize=9, handlelength=1.1, columnspacing=1.5,
    )
    save(figure, "svi-top15")


def draw_completeness(neighborhoods):
    figure = plt.figure(figsize=(8.0, 3.8))
    ax = figure.add_axes((0.02, 0.04, 0.73, 0.92))
    assessed = neighborhoods.svi.notna()
    neighborhoods.assign(assessed=assessed).plot(
        ax=ax, column="assessed", categorical=True, categories=[True, False],
        cmap=ListedColormap([PURPLE, NO_DATA]), **BOUNDARY,
    )
    fit_map(ax, neighborhoods)
    figure.legend(
        handles=[Patch(facecolor=PURPLE, label="All indicators available"),
                 Patch(facecolor=NO_DATA, label="Insufficient data")],
        loc="center left", bbox_to_anchor=(0.745, 0.5), frameon=False, fontsize=10,
    )
    save(figure, "svi-completeness")


def main():
    fields = ["buurtcode", "buurtnaam", *INDICATORS, "svi", *NORMALIZED]
    neighborhoods = gpd.read_file(DATA, columns=fields)
    if len(neighborhoods) != 517 or neighborhoods.svi.notna().sum() != 428:
        raise ValueError("Unexpected coverage in saved SVI results")
    with matplotlib.rc_context({"font.family": "sans-serif", "svg.fonttype": "none", "svg.hashsalt": "amsterdam-svi-chapter"}):
        draw_indicators(neighborhoods)
        draw_weights()
        draw_top15(neighborhoods, validate_top15(neighborhoods))
        draw_completeness(neighborhoods)


if __name__ == "__main__":
    main()
