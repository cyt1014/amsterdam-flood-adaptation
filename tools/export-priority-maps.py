"""Export Chapter 04 maps and linked dashboards from the saved assessment."""

import csv
import json
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib.patches import Patch

from svi_map_style import SVI_COLORS


WEBSITE = Path(__file__).resolve().parents[1]
SOURCE = WEBSITE / "analysis/data/integrated_assessment_v2/integrated_adaptation.gpkg"
OUTPUT = WEBSITE / "outputs/priority"
EXPOSURE_PALETTE = json.loads(Path(__file__).with_name("exposure-palette.json").read_text(encoding="utf-8"))
PHYSICAL = EXPOSURE_PALETTE["highlight"]
EQUITY = SVI_COLORS[3]
INTEGRATED = "#173F6D"
CONTEXT = "#F3F3F3"
INCOMPLETE = EXPOSURE_PALETTE["noData"]
BOUNDARY = {"edgecolor": "#a49b92", "linewidth": 0.28}
FIGURE_SIZE = (3020 / 300, 1590 / 300)


def draw_map(neighborhoods, categories, palette, filename):
    fills = categories.map(palette)
    if fills.isna().any():
        raise ValueError(f"Unexpected display category in {filename}")

    figure = plt.figure(figsize=FIGURE_SIZE, dpi=300, facecolor="white")
    try:
        ax = figure.add_axes((0.055, 0.04, 0.69, 0.93))
        neighborhoods.plot(ax=ax, color=fills, **BOUNDARY)
        left, bottom, right, top = neighborhoods.total_bounds
        ax.set(xlim=(left, right), ylim=(bottom, top), aspect="equal")
        ax.set_axis_off()

        handles = [Patch(facecolor=color, label=label, **BOUNDARY) for label, color in palette.items()]
        figure.legend(
            handles=handles, loc="center left", bbox_to_anchor=(0.755, 0.505),
            borderaxespad=0, frameon=False, fontsize=10.5, labelspacing=0.8, handlelength=1.3,
        )
        figure.savefig(OUTPUT / filename, format="svg", facecolor="white", metadata={"Date": None})
    finally:
        plt.close(figure)


def draw_screen(neighborhoods, flagged, available, label, color, filename):
    other = "Other Assessed"
    missing = "Screen Unavailable"
    if (flagged & ~available).any():
        raise ValueError(f"Priority flag on an unavailable screen in {filename}")
    categories = flagged.map({True: label, False: other}).where(available, missing)
    draw_map(neighborhoods, categories, {label: color, other: CONTEXT, missing: INCOMPLETE}, filename)


def export_physical_dashboard(neighborhoods):
    fields = [
        "buurtcode", "buurtnaam", "eligible_count", "high_exposure_count", "exposure_rate_lower",
        "historic_focus", "pre_1900_count", "exposed_pre_1900", "pre_1900_exposure_rate",
    ]
    available = neighborhoods.valid_count.gt(0)
    sample = neighborhoods.loc[available]
    # Use the original notebook's P80 sample and rounding for the guide lines.
    count = round(float(sample.high_exposure_count.quantile(0.8)), 8)
    rate = float(sample.exposure_rate_lower.quantile(0.8))
    meets_both = available & neighborhoods.high_exposure_count.ge(count) & neighborhoods.exposure_rate_lower.ge(rate)
    if not meets_both.eq(neighborhoods.physical_priority).all():
        raise ValueError("Physical screening guides disagree with the saved priorities")
    if not available.eq(neighborhoods.physical_class.ne("Insufficient Data")).all():
        raise ValueError("Physical assessment coverage disagrees with the saved classes")

    display = neighborhoods[[*fields, "geometry"]].assign(
        assessed=available, priority=neighborhoods.physical_priority,
    )
    rows = [
        {**feature["properties"], "geometry": feature["geometry"]}
        for feature in display.iterfeatures(drop_id=True)
    ]
    dashboard = {
        "thresholds": {"count": count, "rate": rate},
        "bounds": neighborhoods.total_bounds.tolist(),
        "colors": {
            "priority": PHYSICAL, "other": CONTEXT, "unavailable": "#D5D5D5",
            "historic": "#FDBB84", "overlap": EXPOSURE_PALETTE["mapRamp"][-1],
            "boundary": BOUNDARY["edgecolor"],
        },
        "neighborhoods": rows,
    }
    return dashboard


def export_equity_dashboard(neighborhoods, physical_thresholds):
    thresholds_file = SOURCE.with_name("classification_thresholds.csv")
    with thresholds_file.open(encoding="utf-8", newline="") as source:
        baseline = next(row for row in csv.DictReader(source) if float(row["quantile"]) == 0.8)
    rate = float(baseline["exposure_rate_lower"])
    svi_edge = float(baseline["svi_high_lower_edge"])
    if rate != physical_thresholds["rate"]:
        raise ValueError("The equity and physical exposure thresholds differ")
    available = neighborhoods.valid_count.gt(0) & neighborhoods.svi.notna()
    high_svi = neighborhoods.svi_class.isin(["High", "Very High"])
    if not high_svi.eq(neighborhoods.svi.gt(svi_edge)).all():
        raise ValueError("The SVI guide disagrees with the saved Chapter 03 classes")
    qualifies = available & high_svi & neighborhoods.exposure_rate_lower.ge(rate)
    if not available.eq(neighborhoods.joint_complete).all() or not qualifies.eq(neighborhoods.equity_priority).all():
        raise ValueError("The equity dashboard inputs disagree with the saved equity screen")
    fields = [
        "buurtcode", "buurtnaam", "eligible_count", "high_exposure_count", "exposure_rate_lower",
        "svi", "svi_class", "geometry",
    ]
    display = neighborhoods[fields].assign(
        assessed=available, exposure_available=neighborhoods.valid_count.gt(0),
        priority=neighborhoods.equity_priority,
    )
    return {
        "thresholds": {"rate": rate, "svi": svi_edge},
        "bounds": neighborhoods.total_bounds.tolist(),
        "colors": {"priority": EQUITY, "other": CONTEXT, "unavailable": "#D5D5D5", "boundary": "#a49b92"},
        "neighborhoods": [
            {**feature["properties"], "geometry": feature["geometry"]}
            for feature in display.iterfeatures(drop_id=True)
        ],
    }


def main():
    neighborhoods = gpd.read_file(SOURCE.with_name("physical_adaptation.gpkg"))
    equity = gpd.read_file(SOURCE.with_name("buurt_integrated_assessment.gpkg"),
                           columns=["buurtcode", "svi", "svi_class", "joint_complete", "assessment_class"],
                           ignore_geometry=True)
    neighborhoods = neighborhoods.merge(equity, on="buurtcode", validate="one_to_one")
    final = gpd.read_file(SOURCE, columns=["buurtcode", "integrated_class"], ignore_geometry=True)
    neighborhoods = neighborhoods.merge(final, on="buurtcode", validate="one_to_one")
    neighborhoods["physical_priority"] = neighborhoods.physical_class.eq("High Count & High Rate")
    neighborhoods["equity_priority"] = neighborhoods.assessment_class.eq("High Exposure & High Vulnerability")
    physical_data = export_physical_dashboard(neighborhoods)
    equity_data = export_equity_dashboard(neighborhoods, physical_data["thresholds"])
    for kind, variable, dashboard in (
        ("physical", "physicalDashboardData", physical_data),
        ("equity", "equityDashboardData", equity_data),
    ):
        payload = json.dumps(dashboard, separators=(",", ":"), allow_nan=False)
        (OUTPUT / f"{kind}-dashboard-data.js").write_text(
            f"const {variable} = {payload};\n", encoding="utf-8"
        )
    (OUTPUT / "priority-card-colors.css").write_text(
        "".join(
            f".stat-card.priority-{kind} h3 {{ color: {color}; }}\n"
            for kind, color in (("physical", PHYSICAL), ("equity", EQUITY), ("integrated", INTEGRATED))
        ),
        encoding="utf-8",
    )

    # Consolidate the labels for the opening map only.
    display_classes = neighborhoods.integrated_class.replace({
        "Physical Priority": "Physical Priority Only",
        "Social Equity Priority": "Social Equity Priority Only",
        "Partial Assessment": "Incomplete Assessment",
        "Insufficient Data": "Incomplete Assessment",
    })
    overall_palette = {
        "Exposure-based Priority Only": PHYSICAL,
        "Hazard-based Priority Only": EQUITY,
        "Integrated Priority": INTEGRATED,
        "Other Assessed": CONTEXT,
        "Incomplete Assessment": INCOMPLETE,
    }

    with matplotlib.rc_context({"font.family": "sans-serif", "svg.fonttype": "none", "svg.hashsalt": "amsterdam-priority"}):
        draw_map(neighborhoods, display_classes, overall_palette, "adaptation-priorities.svg")
        draw_screen(
            neighborhoods, neighborhoods.physical_priority, neighborhoods.physical_class.ne("Insufficient Data"),
            "Physical Priority", PHYSICAL, "physical-adaptation-priorities.svg",
        )
        draw_screen(
            neighborhoods, neighborhoods.equity_priority, neighborhoods.joint_complete,
            "Social Equity Priority", EQUITY, "social-equity-priorities.svg",
        )


if __name__ == "__main__":
    main()
