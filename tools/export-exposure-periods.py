"""Export neighborhood-level construction-period exposure using the Chapter 02 rules."""

import argparse
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd


WEBSITE = Path(__file__).resolve().parents[1]
PERIODS = ("Pre-1900", "1900-1945", "1946-1970", "1971-2000", "Post-2000", "Unknown")
EXISTING_STATUS = {
    "Pand in gebruik", "Pand in gebruik (niet ingemeten)", "Verbouwing pand",
    "Sloopvergunning verleend",
}
HIGH_CLASSES = {"20 tot 30 cm", "meer dan 30 cm"}
VALID_CLASSES = HIGH_CLASSES | {"0 tot 2 cm", "2 tot 10 cm", "10 tot 15 cm", "15 tot 20 cm"}
COUNTS = ["eligible_count", "high_exposure_count", "valid_count"]


def aggregate(data):
    buildings = gpd.read_file(
        data / "bag/amsterdam_panden.gpkg",
        columns=["identificatie", "status", "aantal_verblijfsobjecten", "bouwjaar"],
    )
    eligible = buildings.loc[
        buildings.status.isin(EXISTING_STATUS) & buildings.aantal_verblijfsobjecten.gt(0),
        ["identificatie", "bouwjaar", "geometry"],
    ]
    neighborhoods = gpd.read_file(
        data / "cbs/amsterdam_buurten_2025.gpkg",
        columns=["buurtcode", "gemeentecode", "water"],
    )
    neighborhoods = neighborhoods.loc[
        neighborhoods.gemeentecode.eq("GM0363") & neighborhoods.water.eq("NEE"),
        ["buurtcode", "geometry"],
    ]
    if eligible.crs != neighborhoods.crs or not eligible.crs.is_projected:
        raise ValueError("Building and neighborhood geometry must use the same projected CRS")
    if not eligible.identificatie.is_unique or not neighborhoods.buurtcode.is_unique:
        raise ValueError("Building or neighborhood IDs are not unique")

    joined = gpd.sjoin(eligible, neighborhoods, how="inner", predicate="intersects")
    candidate_geometry = neighborhoods.geometry.loc[joined.index_right].reset_index(drop=True)
    joined = joined.reset_index(drop=True)
    joined["overlap_area"] = joined.geometry.intersection(candidate_geometry).area
    # Match the notebook's largest positive overlap and its tie-break on neighborhood code.
    assigned = joined.loc[joined.overlap_area.gt(0)].sort_values(
        ["identificatie", "overlap_area", "buurtcode"], ascending=[True, False, True],
    ).drop_duplicates("identificatie")
    fcab = gpd.read_file(
        data / "fcab/amsterdam_fcab.gpkg", ignore_geometry=True,
        columns=["identificatie_bag", "waterdiepte_klasse"],
    )
    scored = assigned[["identificatie", "buurtcode", "bouwjaar"]].merge(
        fcab, left_on="identificatie", right_on="identificatie_bag", how="left", validate="one_to_one",
    )
    years = pd.to_numeric(scored.bouwjaar, errors="coerce").replace([1005, 9999], float("nan"))
    scored["period"] = pd.cut(
        years, [0, 1899, 1945, 1970, 2000, 2026], labels=PERIODS[:-1],
    ).cat.add_categories(["Unknown"]).fillna("Unknown")
    # Official unknown, unmatched, and invalid classes remain eligible without a valid score.
    scored["high"] = scored.waterdiepte_klasse.isin(HIGH_CLASSES)
    scored["valid"] = scored.waterdiepte_klasse.isin(VALID_CLASSES)
    counts = scored.groupby(["period", "buurtcode"], observed=True).agg(
        eligible_count=("identificatie", "count"),
        high_exposure_count=("high", "sum"),
        valid_count=("valid", "sum"),
    )
    return counts, neighborhoods.buurtcode


def validate(counts, codes, data):
    published = data / "building_exposure_v2"
    city = pd.read_csv(published / "city_exposure_by_construction_period.csv", index_col="construction_period")
    if tuple(city.index) != PERIODS:
        raise ValueError("Construction period labels or order differ from Chapter 02.3")
    by_period = counts.groupby(level="period", observed=True).sum()
    by_period.index = by_period.index.astype(str)
    by_period = by_period.reindex(PERIODS)
    by_period["exposure_rate"] = by_period.high_exposure_count / by_period.eligible_count * 100
    by_period["coverage_rate"] = by_period.valid_count / by_period.eligible_count * 100
    by_period["exposure_rate_upper"] = (
        (by_period.high_exposure_count + by_period.eligible_count - by_period.valid_count)
        / by_period.eligible_count * 100
    )
    pd.testing.assert_frame_equal(by_period, city[by_period.columns], check_names=False)

    all_buildings = pd.read_csv(published / "buurt_building_exposure.csv", index_col="buurtcode")
    if set(codes) != set(all_buildings.index):
        raise ValueError("The study neighborhoods differ from the published results")
    neighborhood_totals = counts.groupby(level="buurtcode").sum().reindex(all_buildings.index, fill_value=0)
    pd.testing.assert_frame_equal(neighborhood_totals, all_buildings[COUNTS])

    historic = pd.read_csv(published / "buurt_building_age.csv", index_col="buurtcode")
    historic_counts = counts.loc["Pre-1900"].reindex(historic.index, fill_value=0)
    pd.testing.assert_frame_equal(
        historic_counts,
        historic[["pre_1900_count", "exposed_pre_1900", "valid_pre_1900"]].fillna(0).astype(int).set_axis(COUNTS, axis=1),
    )
    print(f"Verified all six periods against Chapter 02.3, including Pre-1900 counts for {len(codes)} neighborhoods.")
    print(by_period.round(2).to_string())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=WEBSITE / "analysis/data")
    args = parser.parse_args()
    counts, codes = aggregate(args.data_dir)
    validate(counts, codes, args.data_dir)
    # Keep one geometry in the explorer and export only the three counts for each group.
    period_counts = {
        period: {code: list(row) for code, *row in counts.loc[period].itertuples()}
        for period in PERIODS
    }
    output = WEBSITE / "outputs/exposure/construction-periods.js"
    output.write_text(
        "const constructionPeriodCounts = " + json.dumps(period_counts, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
