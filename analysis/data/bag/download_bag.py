#!/usr/bin/env python
"""Acquire and QA Amsterdam BAG Pand; no flood exposure, buffers or notebook execution.

Run with an environment containing requests, geopandas, shapely, pandas, numpy,
pyogrio, pyproj, rasterio and matplotlib. Default output: this script's directory.
All writes stay in the selected output directory. Existing primary outputs are
not overwritten. Interrupted downloads can resume from selected-feature caches.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import csv
import gzip
import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
import platform
import threading
import time
from urllib.parse import parse_qs, urlparse

import geopandas as gpd
import numpy as np
import pandas as pd
import requests
import shapely
from shapely.geometry import box, shape

# Avoid duplicating large JSON/URI columns into contiguous Arrow allocations.
pd.options.mode.string_storage = "python"

BASE = "https://api.pdok.nl/kadaster/bag/ogc/v2"
RD = "http://www.opengis.net/def/crs/EPSG/0/28992"
LOCAL_TZ = ZoneInfo("America/New_York")
SAMPLES = {
    "Historic center": (121000, 487000, 122000, 488000),
    "Port / industrial": (113000, 489000, 115000, 490000),
    "Outer residential (Holendrecht)": (125500, 478500, 127500, 480000),
    "Weesp": (130500, 478000, 132500, 479500),
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def dump_json(path, data):
    path = Path(path)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def compact(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def counts(series):
    return {str(k): int(v) for k, v in series.fillna("<NULL>").value_counts(dropna=False).items()}


class Client:
    def __init__(self, out):
        self.out = out
        self.lock = threading.Lock()
        self.request_log = []

    def get(self, url, params=None):
        if urlparse(url).hostname != "api.pdok.nl":
            raise RuntimeError(f"Unexpected pagination host: {url}")
        for attempt in range(1, 6):
            entry = {"started_utc": utc_now(), "attempt": attempt}
            try:
                response = requests.get(url, params=params, timeout=(20, 120), headers={"User-Agent": "Amsterdam-BAG-acquisition-quality-review/1.0", "Accept": "application/json"})
                entry.update(url=response.url, status=response.status_code, bytes=len(response.content), content_crs=response.headers.get("Content-Crs"))
                response.raise_for_status()
                data = response.json()
                entry["response_sha256"] = hashlib.sha256(response.content).hexdigest()
                with self.lock:
                    self.request_log.append(entry)
                return data, response, entry
            except (requests.RequestException, ValueError) as exc:
                entry["error"] = str(exc)
                with self.lock:
                    self.request_log.append(entry)
                if attempt == 5:
                    raise
                time.sleep(min(2 ** attempt, 15))
        raise AssertionError("unreachable")


def query_parameters(geometry, limit):
    return {
        "f": "json", "limit": limit, "crs": RD, "bbox-crs": RD,
        "bbox": ",".join(format(v, ".17g") for v in geometry.bounds),
        "filter": "S_INTERSECTS(geometry, " + shapely.to_wkt(geometry, rounding_precision=-1, trim=True) + ")",
        "filter-crs": RD, "filter-lang": "cql2-text", "profile": "rel-as-uri",
    }


def download_query(client, out, name, params, city, cache_fingerprint, use_cache=True):
    """Follow server next links; cache only exact-city selected features, never outside-city buildings."""
    url = requests.Request("GET", BASE + "/collections/pand/items", params=params).prepare().url
    first_url = url
    selected = []
    entries = []
    visited = set()
    candidate_ids = set()
    within_query_duplicates = []
    page = 0
    server_counts = []
    while url:
        if url in visited:
            raise RuntimeError(f"Pagination loop: {name}")
        visited.add(url)
        parsed = urlparse(url)
        query = parse_qs(parsed.query)
        for key in ["bbox", "bbox-crs", "crs", "filter", "filter-crs", "profile"]:
            same = query.get(key) == [str(params[key])]
            if key == "bbox" and query.get(key):
                same = [float(v) for v in query[key][0].split(",")] == [float(v) for v in params[key].split(",")]
            if not same:
                raise RuntimeError(f"Pagination changed {key}: {name}")
        page += 1
        cache = out / "raw" / f"{name}_page_{page:04d}.json.gz"
        if use_cache and cache.exists():
            with gzip.open(cache, "rt", encoding="utf-8") as f:
                record = json.load(f)
            if record["fingerprint"] != cache_fingerprint or record["url"] != url:
                raise RuntimeError("Cache belongs to another query or source boundary; use a new output directory")
        else:
            data, response, request_entry = client.get(url)
            if RD not in response.headers.get("Content-Crs", ""):
                raise RuntimeError("Server did not confirm RD New output coordinates")
            features = data.get("features", [])
            if data.get("type") != "FeatureCollection" or data.get("numberReturned") != len(features):
                raise RuntimeError("Invalid feature count or response structure")
            next_links = [l["href"] for l in data.get("links", []) if l.get("rel") == "next"]
            if len(next_links) > 1:
                raise RuntimeError("Multiple next links")
            keep = []
            empty_geometry_ids = []
            spatial_errors = []
            for feature in features:
                geom = feature.get("geometry")
                if geom is None:
                    empty_geometry_ids.append(feature.get("id"))
                    continue
                geom_obj = shape(geom)
                if geom_obj.is_empty:
                    empty_geometry_ids.append(feature.get("id"))
                    continue
                try:
                    include = bool(geom_obj.intersects(city))
                except shapely.errors.GEOSException:
                    # Diagnostic repair only; stored geometry is never repaired.
                    include = bool(shapely.make_valid(geom_obj).intersects(city))
                    spatial_errors.append(feature.get("id"))
                if include:
                    keep.append(feature)
            record = {
                "fingerprint": cache_fingerprint, "url": url, "request": request_entry,
                "api_timestamp": data.get("timeStamp"), "numberReturned": len(features),
                "numberMatched": data.get("numberMatched"), "candidate_feature_ids": [f.get("id") for f in features],
                "selected_features": keep, "excluded_outside_city": len(features) - len(keep) - len(empty_geometry_ids),
                "empty_geometry_candidate_ids": empty_geometry_ids, "diagnostic_repair_predicate_ids": spatial_errors,
                "next_url": next_links[0] if next_links else None,
                "cache_note": "Only selected Amsterdam geometries/properties retained; response hash refers to original HTTP bytes.",
            }
            with gzip.open(cache, "wt", encoding="utf-8", compresslevel=6) as f:
                json.dump(record, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        for fid in record["candidate_feature_ids"]:
            if fid in candidate_ids:
                within_query_duplicates.append(fid)
            candidate_ids.add(fid)
        selected.extend(record["selected_features"])
        if isinstance(record.get("numberMatched"), int):
            server_counts.append(record["numberMatched"])
        entry = {k: v for k, v in record.items() if k not in ["selected_features", "candidate_feature_ids", "fingerprint"]}
        entry.update(page=page, selected_count=len(record["selected_features"]), cache_file=str(cache.relative_to(out)))
        entries.append(entry)
        url = record["next_url"]
        if page % 10 == 0:
            print(f"{name}: page {page}, selected {len(selected):,}", flush=True)
    returned = sum(e["numberReturned"] for e in entries)
    if within_query_duplicates:
        raise RuntimeError(f"Duplicate IDs within one paginated query: {name}")
    if server_counts and (len(set(server_counts)) != 1 or server_counts[0] != returned):
        raise RuntimeError(f"Server total mismatch: {name}")
    summary = {
        "name": name, "first_url": first_url, "params": params, "pages": page,
        "api_returned": returned, "selected_returned": len(selected),
        "outside_city": sum(e["excluded_outside_city"] for e in entries),
        "empty_geometry_candidate_ids": [x for e in entries for x in e["empty_geometry_candidate_ids"]],
        "diagnostic_repair_predicate_ids": [x for e in entries for x in e["diagnostic_repair_predicate_ids"]],
        "within_query_duplicates": len(within_query_duplicates), "terminal_next_absent": entries[-1]["next_url"] is None,
        "independent_server_count_available": bool(server_counts), "page_records": entries,
    }
    print(f"{name}: complete, {page} pages, {returned:,} candidates, {len(selected):,} selected", flush=True)
    return selected, summary


def status_advice(status):
    if status == "Pand in gebruik":
        return "建议作为现有建筑主要分析对象"
    if status == "Pand in gebruik (niet ingemeten)":
        return "建议纳入现有建筑，单独标记尚未最终测绘"
    if status == "Verbouwing pand":
        return "建议纳入现有建筑，标记改建状态"
    if status == "Sloopvergunning verleend":
        return "建议作为可能仍存在的建筑保留，另作敏感性检查；获拆除许可不等于已拆除"
    if status == "Pand buiten gebruik":
        return "结构资产分析可单列；不宜自动视为有人使用的建筑"
    if status == "Bouw gestart":
        return "在建建筑单列，后续可设扩展情景"
    if status in ["Pand gesloopt", "Niet gerealiseerd pand", "Pand ten onrechte opgevoerd", "Bouwvergunning verleend"]:
        return "保留原始记录，建议不纳入现有在用建筑基准"
    return "需按官方状态定义人工核对"


def check_empty_buurten(client, out, buurten, buurt_summary, city, fingerprint, limit):
    checks = []
    empty = buurt_summary[(buurt_summary.water == "NEE") & (buurt_summary.intersecting_pand_count == 0)]
    for code in empty.buurtcode:
        row = buurten.loc[buurten.buurtcode == code].iloc[0]
        features, summary = download_query(client, out, "empty_" + code, query_parameters(row.geometry.convex_hull, limit), city, fingerprint, use_cache=False)
        exact = sum(shape(f["geometry"]).intersects(row.geometry) for f in features)
        checks.append({"buurtcode": code, "buurtnaam": row.buurtnaam, "fresh_exact_buurt_count": int(exact), "query": summary})
        if exact:
            raise RuntimeError(f"Zero-building buurt independently returned buildings: {code}")
    return checks


def render_coverage(gdf, municipality, metadata_version, output_path):
    """Render only footprint/boundary QA; no flood raster values are accessed."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    fig = plt.figure(figsize=(18, 10), layout="constrained")
    grid = fig.add_gridspec(2, 3, width_ratios=[1.45, 1, 1])
    overview = fig.add_subplot(grid[:, 0])
    gdf[["geometry"]].plot(ax=overview, color="#245e91", edgecolor="none", rasterized=True)
    municipality.boundary.plot(ax=overview, color="#b91c1c", linewidth=.8)
    overview.set_title(f"Amsterdam, including Weesp\n{len(gdf):,} Pand footprints | all statuses", fontsize=13)
    overview.set_aspect("equal")
    for index, (name, bounds) in enumerate(SAMPLES.items()):
        ax = fig.add_subplot(grid[index // 2, 1 + index % 2])
        subset = gdf.loc[gdf.geometry.intersects(box(*bounds)), ["geometry"]]
        subset.plot(ax=ax, facecolor="#77add1", edgecolor="#244b66", linewidth=.15)
        municipality.boundary.plot(ax=ax, color="#b91c1c", linewidth=.8)
        ax.set_xlim(bounds[0], bounds[2]); ax.set_ylim(bounds[1], bounds[3])
        ax.set_title(f"{name}\n{len(subset):,} footprints; independent API check passed", fontsize=11)
        gpd.GeoSeries([box(*bounds)], crs=gdf.crs).boundary.plot(ax=overview, color="#b45309", linewidth=.8)
        for axis in [ax.xaxis, ax.yaxis]:
            axis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1000:.1f}"))
        ax.set_xlabel("RD Easting (km)"); ax.set_ylabel("RD Northing (km)")
    for axis in [overview.xaxis, overview.yaxis]:
        axis.set_major_formatter(FuncFormatter(lambda value, _: f"{value / 1000:.0f}"))
    overview.set_xlabel("RD Easting (km)"); overview.set_ylabel("RD Northing (km)")
    fig.suptitle("BAG building coverage quality check — full footprints retained", fontsize=19)
    fig.text(.01, .002, f"Source: PDOK / Kadaster BAG v2; collection updated {metadata_version}. Red: CBS 2025 municipal boundary. No flood exposure calculated.", fontsize=9)
    fig.savefig(output_path, dpi=190, bbox_inches="tight")
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--limit", type=int, default=1000)
    args = parser.parse_args()
    if not 1 <= args.limit <= 1000 or not 1 <= args.workers <= 3:
        parser.error("limit must be 1..1000, workers 1..3")
    out = args.output_dir.resolve()
    root = args.project_root.resolve()
    if (out / "amsterdam_panden.gpkg").exists():
        raise FileExistsError("Primary output exists; use --output-dir with a new directory")
    out.mkdir(parents=True, exist_ok=True)
    for folder in ["raw", "metadata"]:
        (out / folder).mkdir(exist_ok=True)
    started = utc_now()
    protected = [root / "data/cbs/amsterdam_gemeenten_2025.gpkg", root / "data/cbs/amsterdam_buurten_2025.gpkg",
                 root / "Amsterdam_python-selected/01_flood_hazard_analysis.ipynb"] + sorted(root.rglob("*.tif"))
    protected = [p for p in protected if out not in p.parents]
    original_hashes = {str(p): sha256(p) for p in protected}
    dump_json(out / "protected_inputs_sha256.json", original_hashes)
    municipality = gpd.read_file(protected[0])
    buurten = gpd.read_file(protected[1])
    assert municipality.crs.to_epsg() == buurten.crs.to_epsg() == 28992
    assert set(municipality.gemeentecode) == set(buurten.gemeentecode) == {"GM0363"}
    assert set(municipality.water) == {"JA", "NEE"}
    city = municipality.geometry.union_all()
    assert city.is_valid
    client = Client(out)
    metadata = {}
    for name, path in {"landing": "", "openapi": "/api", "conformance": "/conformance", "collections": "/collections", "pand_collection_before": "/collections/pand", "pand_schema": "/collections/pand/schema", "pand_queryables": "/collections/pand/queryables"}.items():
        data, _, _ = client.get(BASE + path, {"f": "json"})
        metadata[name] = data
        dump_json(out / "metadata" / f"{name}.json", data)
    # Actual /pand/items does not advertise resultType: no independent hit count.
    endpoint = metadata["openapi"]["paths"]["/collections/pand/items"]["get"]
    declared_names = []
    for param in endpoint["parameters"]:
        if "$ref" in param:
            param = metadata["openapi"]["components"]["parameters"][param["$ref"].split("/")[-1]]
        declared_names.append(param["name"])
    assert {"cursor", "bbox", "bbox-crs", "filter", "filter-crs", "crs", "limit"}.issubset(declared_names)
    metadata_version = metadata["pand_collection_before"].get("updated")
    cache_fingerprint = hashlib.sha256(compact({"municipality_hash": original_hashes[str(protected[0])], "updated": metadata_version, "limit": args.limit, "selection": "intersects_full_city_preserve_geometry_v1"}).encode()).hexdigest()
    tiles = []
    minx, miny, maxx, maxy = city.bounds
    for x in range(math.floor(minx / 5000) * 5000, math.ceil(maxx / 5000) * 5000, 5000):
        for y in range(math.floor(miny / 5000) * 5000, math.ceil(maxy / 5000) * 5000, 5000):
            intersection = city.intersection(box(x, y, x + 5000, y + 5000))
            if intersection.is_empty or intersection.area == 0:
                continue
            hull = intersection.convex_hull
            tiles.append((f"tile_{x}_{y}", hull, query_parameters(hull, args.limit)))
    query_union = shapely.union_all([h for _, h, _ in tiles])
    uncovered = city.difference(query_union).area
    assert uncovered < 1e-5, f"Uncovered municipal area: {uncovered} m2"
    dump_json(out / "metadata/query_plan.json", {"grid_size_m": 5000, "uncovered_city_area_m2": uncovered,
              "queries": [{"name": name, "geometry_wkt": shapely.to_wkt(h, rounding_precision=-1), "params": params} for name, h, params in tiles]})
    print(f"Downloading {len(tiles)} spatial partitions, {args.workers} workers", flush=True)
    def fetch_tile(tile):
        name, _, params = tile
        return download_query(client, out, name, params, city, cache_fingerprint)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        downloaded = list(pool.map(fetch_tile, tiles))
    unique = {}
    duplicates = 0
    for features, _ in downloaded:
        for f in features:
            fid = f["id"]
            if fid in unique:
                duplicates += 1
                if compact(f) != compact(unique[fid]):
                    raise RuntimeError(f"Conflicting repeated feature: {fid}")
            else:
                unique[fid] = f
    features = sorted(unique.values(), key=lambda f: (f["properties"].get("identificatie") or "", f["id"]))
    properties = sorted({k for f in features for k in f["properties"]})
    source_missing = {k: {"null": sum(f["properties"].get(k) is None for f in features), "blank": sum(f["properties"].get(k) == "" for f in features),
                         "empty_array": sum(f["properties"].get(k) == [] for f in features)} for k in properties}
    source_usages = Counter(u for f in features for u in (f["properties"].get("gebruiksdoel") or "").split(",") if u)
    rows = []
    geoms = []
    for f in features:
        props = f["properties"]
        row = {k: compact(v) if isinstance(v, (list, dict)) else v for k, v in props.items()}
        row["pdok_feature_id"] = f["id"]
        row["source_properties_json"] = compact(props)
        assert isinstance(props.get("identificatie"), str)
        row["identificatie"] = props["identificatie"]
        uses = [s.strip() for s in props.get("gebruiksdoel", "").split(",") if s.strip()] if props.get("gebruiksdoel") is not None else []
        row["qa_gebruiksdoelen_json"] = compact(uses)
        row["qa_gebruiksdoel_count"] = len(uses)
        row["qa_relation_count"] = len(props.get("verblijfsobject") or [])
        rows.append(row)
        geoms.append(shape(f["geometry"]))
    # All raw source properties are now in lossless JSON, and coordinates in GEOS.
    # Release bulky GeoJSON coordinate lists before allocating tabular columns.
    downloaded = [([], summary) for _, summary in downloaded]
    unique.clear()
    features.clear()
    del unique, features
    f = props = row = None
    gdf = gpd.GeoDataFrame(rows, geometry=geoms, crs="EPSG:28992")
    del rows, geoms
    assert not gdf.identificatie.duplicated().any(), "Duplicate BAG IDs cannot be silently collapsed"
    for col in ["bouwjaar", "aantal_verblijfsobjecten"]:
        if col in gdf:
            gdf[col] = pd.array(gdf[col], dtype="Int64")
    gdf["qa_area_m2"] = gdf.geometry.area
    gdf["qa_geometry_valid"] = gdf.geometry.is_valid
    gdf["qa_geometry_empty"] = gdf.geometry.is_empty
    gdf["qa_city_fully_covered"] = gdf.geometry.apply(city.covers)
    # Intersections below are only administrative-boundary QA. Geometry remains untouched.
    overlap = []
    for geom in gdf.geometry:
        try:
            overlap.append(geom.intersection(city).area)
        except shapely.errors.GEOSException:
            overlap.append(shapely.make_valid(geom).intersection(city).area)
    gdf["qa_city_overlap_m2"] = overlap
    gdf["qa_city_touch_only"] = gdf.qa_city_overlap_m2 == 0
    matches = gpd.sjoin(gdf[["identificatie", "geometry"]], buurten[["buurtcode", "buurtnaam", "wijkcode", "water", "geometry"]], how="left", predicate="intersects")
    matches.drop(columns="geometry").to_csv(out / "building_buurt_matches.csv.gz", index=False, compression="gzip", encoding="utf-8")
    buurt_lists = matches.groupby(level=0).buurtcode.agg(lambda s: sorted(set(s.dropna())))
    gdf["qa_buurtcodes_json"] = [compact(buurt_lists.get(i, [])) for i in gdf.index]
    gdf["qa_buurt_match_count"] = [len(buurt_lists.get(i, [])) for i in gdf.index]
    # SA is Driemond (already Amsterdam before the merger); SB..SE cover Weesp.
    weesp_wijken = {"WK0363SB", "WK0363SC", "WK0363SD", "WK0363SE"}
    weesp_buurten = buurten[buurten.wijkcode.isin(weesp_wijken)]
    assert "Weesp Centrum" in set(weesp_buurten.buurtnaam)
    weesp_geom = weesp_buurten.geometry.union_all()
    gdf["qa_intersects_weesp"] = gdf.geometry.intersects(weesp_geom)
    buurt_counts = matches.groupby("buurtcode").identificatie.nunique()
    buurt_summary = buurten.drop(columns="geometry").copy()
    buurt_summary["intersecting_pand_count"] = buurt_summary.buurtcode.map(buurt_counts).fillna(0).astype(int)
    buurt_summary.to_csv(out / "buurt_coverage_counts.csv", index=False, encoding="utf-8-sig")
    sample_checks = {}
    for name, bounds in SAMPLES.items():
        sample_geom = box(*bounds)
        sample_name = "sample_" + name.lower().replace(" / ", "_").replace(" ", "_")
        sampled, summary = download_query(client, out, sample_name, query_parameters(sample_geom, args.limit), city, cache_fingerprint, use_cache=False)
        # Match exact sample geometry as well as city; bbox candidates alone are insufficient.
        fresh = {f["id"] for f in sampled if shape(f["geometry"]).intersects(sample_geom)}
        stored = set(gdf.loc[gdf.geometry.intersects(sample_geom), "pdok_feature_id"])
        sample_checks[name] = {"bounds_rd": list(bounds), "fresh_api_unique": len(fresh), "download_unique": len(stored),
                              "missing_ids": sorted(fresh - stored), "extra_ids": sorted(stored - fresh), "identical": fresh == stored, "query": summary}
        if fresh != stored:
            raise RuntimeError(f"Independent coverage check failed: {name}")
    empty_buurt_checks = check_empty_buurten(client, out, buurten, buurt_summary, city, cache_fingerprint, args.limit)
    collection_after, _, _ = client.get(BASE + "/collections/pand", {"f": "json"})
    dump_json(out / "metadata/pand_collection_after.json", collection_after)
    if collection_after.get("updated") != metadata_version:
        raise RuntimeError("Collection updated during download; rerun in a new output directory")
    # Write only the city-selected full footprints, retaining all statuses and source properties.
    gpkg = out / "amsterdam_panden.gpkg"
    gdf.to_file(gpkg, layer="panden", driver="GPKG", engine="pyogrio")
    check = gpd.read_file(gpkg, layer="panden")
    assert len(check) == len(gdf) and check.crs.to_epsg() == 28992
    assert list(check.identificatie) == list(gdf.identificatie)
    for col in gdf.columns:
        if col == "geometry":
            assert bool(shapely.equals_exact(check.geometry.array, gdf.geometry.array, tolerance=0).all())
        elif pd.api.types.is_numeric_dtype(gdf[col]):
            assert np.allclose(check[col].astype(float), gdf[col].astype(float), equal_nan=True), col
        else:
            assert list(check[col].fillna("<NULL>").astype(str)) == list(gdf[col].fillna("<NULL>").astype(str)), col
    # Check original properties exactly, including arrays/nulls, using the lossless JSON column.
    assert list(check.source_properties_json) == list(gdf.source_properties_json)
    import rasterio
    raster = root / "Amsterdam_python-selected/data/processed/pluvial_70mm_1h_amsterdam.tif"
    with rasterio.open(raster) as src:
        raster_info = {"path": str(raster), "crs": str(src.crs), "bounds": list(src.bounds), "resolution": list(src.res),
                       "transform": list(src.transform), "size": [src.width, src.height], "nodata": src.nodata,
                       "same_crs": src.crs.to_epsg() == 28992,
                       "footprints_outside_raster_rectangle": int((~gdf.geometry.covered_by(box(*src.bounds))).sum()),
                       "pixel_values_read": False, "valid_water_depth_coverage_not_tested": True}
    year = datetime.now(LOCAL_TZ).year
    years = pd.to_numeric(gdf.bouwjaar, errors="coerce")
    year_bins = {"null": int(years.isna().sum()), "zero": int((years == 0).sum()), "before_1600_positive": int(((years > 0) & (years < 1600)).sum())}
    for lo, hi in [(1600, 1799), (1800, 1899), (1900, 1944), (1945, 1969), (1970, 1989), (1990, 2009), (2010, 2019), (2020, year)]:
        year_bins[f"{lo}_{hi}"] = int(years.between(lo, hi).sum())
    year_bins["future"] = int((years > year).sum())
    year_bins["negative"] = int((years < 0).sum())
    usages = source_usages
    missing = source_missing
    for value in missing.values():
        value["null_pct"] = value["null"] / len(gdf) * 100
    area_flags = gdf[(gdf.qa_area_m2 < 1) | (gdf.qa_area_m2 > 100000) | (~gdf.qa_geometry_valid)]
    area_flags.drop(columns="geometry").to_csv(out / "geometry_area_review.csv", index=False, encoding="utf-8-sig")
    gdf.loc[(years < 1000) | (years > year), ["identificatie", "bouwjaar", "status", "documentdatum", "documentnummer"]].to_csv(out / "construction_year_review.csv", index=False, encoding="utf-8-sig")
    mismatch = gdf.qa_relation_count != gdf.aantal_verblijfsobjecten
    quality = {
        "total_buildings": len(gdf), "unique_bag_ids": int(gdf.identificatie.nunique()), "unique_pdok_ids": int(gdf.pdok_feature_id.nunique()),
        "id_python_type_counts": dict(Counter(type(v).__name__ for v in gdf.identificatie)),
        "ids_not_16_digits": int((~gdf.identificatie.str.fullmatch(r"\d{16}")).sum()), "leading_zero_ids": int(gdf.identificatie.str.startswith("0").sum()),
        "crs": str(gdf.crs), "bounds": gdf.total_bounds.tolist(), "geometry_types": counts(gdf.geom_type),
        "null_geometry": int(gdf.geometry.isna().sum()), "empty_geometry": int(gdf.qa_geometry_empty.sum()), "invalid_geometry": int((~gdf.qa_geometry_valid).sum()),
        "area_m2_quantiles": {str(k): float(v) for k, v in gdf.qa_area_m2.quantile([0, .01, .05, .5, .95, .99, 1]).items()},
        "nonpositive_area": int((gdf.qa_area_m2 <= 0).sum()), "area_below_1_m2": int((gdf.qa_area_m2 < 1).sum()), "area_above_100000_m2": int((gdf.qa_area_m2 > 100000).sum()),
        "status_counts": counts(gdf.status), "status_recommendations": {s: status_advice(s) for s in sorted(gdf.status.dropna().unique())},
        "bouwjaar_min": int(years.min()) if years.notna().any() else None, "bouwjaar_max": int(years.max()) if years.notna().any() else None,
        "bouwjaar_bins": year_bins, "bouwjaar_below_1000": int((years < 1000).sum()), "bouwjaar_future": int((years > year).sum()),
        "usage_combinations": counts(gdf.gebruiksdoel), "usage_memberships": dict(usages.most_common()),
        "multi_use_buildings": int((gdf.qa_gebruiksdoel_count > 1).sum()), "missing_usage_with_zero_vbo": int((gdf.gebruiksdoel.isna() & (gdf.aantal_verblijfsobjecten == 0)).sum()),
        "missing_usage_with_positive_vbo": int((gdf.gebruiksdoel.isna() & (gdf.aantal_verblijfsobjecten > 0)).sum()),
        "relation_count_mismatch": int(mismatch.sum()), "missing_fields": missing,
        "city_fully_covered": int(gdf.qa_city_fully_covered.sum()), "city_cross_boundary_or_touch": int((~gdf.qa_city_fully_covered).sum()), "touch_only": int(gdf.qa_city_touch_only.sum()),
        "buurt_unmatched": int((gdf.qa_buurt_match_count == 0).sum()), "buurt_multiple_matches": int((gdf.qa_buurt_match_count > 1).sum()),
        "land_buurten_with_zero_buildings": buurt_summary.loc[(buurt_summary.water == "NEE") & (buurt_summary.intersecting_pand_count == 0), ["buurtcode", "buurtnaam"]].to_dict("records"),
        "weesp_buildings": int(gdf.qa_intersects_weesp.sum()), "weesp_wijk_codes": sorted(set(weesp_buurten.wijkcode)),
        "weesp_buurt_counts": buurt_summary.loc[buurt_summary.wijkcode.isin(weesp_wijken), ["buurtcode", "buurtnaam", "intersecting_pand_count"]].to_dict("records"),
        "raster_compatibility": raster_info, "samples": sample_checks, "zero_building_buurt_api_checks": empty_buurt_checks,
        "full_geometry_roundtrip_exact": True, "all_properties_roundtrip_checked": True,
    }
    quality["status_counts"].setdefault("Pand buiten gebruik", 0)
    quality["status_recommendations"].setdefault("Pand buiten gebruik", status_advice("Pand buiten gebruik"))
    dump_json(out / "validation_details.json", quality)
    descriptions = {
        "identificatie": ("BAG Pand 标识；16 位字符串，保留前导零", "string", "identifier"),
        "geometry": ("原始完整建筑轮廓，不裁切、不缓冲、不修复", "Polygon/MultiPolygon", "EPSG:28992; metre"),
        "bouwjaar": ("建造年份；0、过早及未来年份保留并标记核查", "nullable integer", "year"),
        "status": ("API 返回的原始建筑生命周期状态；不按状态删除", "string", "category"),
        "gebruiksdoel": ("原始逗号分隔用途组合；由关联使用单元汇总，不简化为单一用途", "nullable string", "multiple categories"),
        "aantal_verblijfsobjecten": ("API 返回的关联使用单元数量，不等于住户或人口数量", "nullable integer", "count"),
        "verblijfsobject": ("原始关系 URI 数组以 JSON 文本无损保存；null 保持 null", "nullable JSON array text", "URI list"),
        "documentdatum": ("原始文书日期，不是数据快照时间或保证的最近更新日期", "nullable string", "date"),
        "documentnummer": ("原始文书编号", "nullable string", "identifier"),
        "geconstateerd": ("原始已发现标识；不据此改变状态", "nullable string", "flag"),
        "rdf_seealso": ("原始 BAG linked-data URI", "nullable string", "URI"),
        "pdok_feature_id": ("原始 GeoJSON feature.id；PDOK UUID，与 BAG identificatie 分开保存", "string", "UUID"),
        "source_properties_json": ("全部原始 properties 的 JSON；保留数组、null、类型供追溯", "JSON object text", "source snapshot"),
        "qa_area_m2": ("完整建筑轮廓平面面积；仅数据质量检查", "real", "m2"),
        "qa_geometry_valid": ("OGC 几何有效性检查结果", "boolean", "flag"),
        "qa_geometry_empty": ("几何为空检查结果", "boolean", "flag"),
        "qa_city_fully_covered": ("完整轮廓是否被市界水陆并集覆盖", "boolean", "flag"),
        "qa_city_overlap_m2": ("与市界的相交面积，仅用于边界质量诊断；不改变轮廓", "real", "m2"),
        "qa_city_touch_only": ("与市界相接但面积交集为零", "boolean", "flag"),
        "qa_gebruiksdoelen_json": ("原始逗号分隔用途的列表形式；保留所有用途", "JSON array text", "categories"),
        "qa_gebruiksdoel_count": ("用途标签数量，0 表示没有用途标签，不能当作非住宅分类", "integer", "count"),
        "qa_relation_count": ("原始 verblijfsobject 关系数组元素数", "integer", "count"),
        "qa_buurtcodes_json": ("相交的 CBS 2025 Buurt 代码，允许跨界多匹配", "JSON array text", "identifier list"),
        "qa_buurt_match_count": ("相交 Buurt 数量；不是唯一归属分配", "integer", "count"),
        "qa_intersects_weesp": ("是否与 Weesp 的 CBS Buurt 集合相交，仅覆盖核查", "boolean", "flag"),
    }
    with (out / "field_dictionary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["field", "original_api_field", "storage_type", "unit_or_role", "description_zh", "source_schema"])
        writer.writeheader()
        for field in gdf.columns:
            desc, typ, unit = descriptions.get(field, ("API 原始字段，完整保留；含义以 schema 为准", str(gdf[field].dtype), ""))
            writer.writerow({"field": field, "original_api_field": field in properties or field == "geometry", "storage_type": typ, "unit_or_role": unit,
                             "description_zh": desc, "source_schema": BASE + "/collections/pand/schema?f=json"})
    render_coverage(gdf, municipality, metadata_version, out / "building_coverage_check.png")
    current_hashes = {str(p): sha256(p) for p in protected}
    assert current_hashes == original_hashes, "An existing protected input changed during this run"
    page_times = [page["request"]["started_utc"] for _, summary in downloaded for page in summary["page_records"]]
    provenance = {
        "task": "Amsterdam Pluvial Flood Risk Assessment and Adaptation Prioritization: building acquisition and QA only",
        "api": BASE, "provider": "Kadaster (LV-BAG), delivered by PDOK", "license": "Public Domain Mark 1.0",
        "collection": "pand", "download_started_utc": min([started] + page_times), "processing_started_utc": started,
        "feature_download_started_utc": min(page_times), "feature_download_completed_utc": max(page_times),
        "download_completed_utc": utc_now(), "download_local_timezone": "America/New_York",
        "download_local_time": datetime.now(LOCAL_TZ).isoformat(), "collection_updated_before": metadata_version, "collection_updated_after": collection_after.get("updated"),
        "update_frequency": "daily", "transactional_snapshot_guaranteed": False, "historical_datetime_query_supported": False,
        "selection": "Server spatial query using convex hulls of municipal intersections with 5 km tiles; then exact local intersects with union of both GM0363 water/land records; original full footprints retained",
        "boundary_records": len(municipality), "boundary_water_counts": counts(municipality.water), "municipality": "GM0363", "crs": "EPSG:28992",
        "query_tile_count": len(tiles), "uncovered_municipal_area_m2": uncovered, "page_limit": args.limit, "pagination": "Follow original server rel=next cursor until absent; do not construct cursors",
        "download_queries": [summary for _, summary in downloaded], "selected_duplicates_across_tiles": duplicates, "conflicting_duplicates": 0,
        "independent_server_total_available": any(s["independent_server_count_available"] for _, s in downloaded),
        "probe_notes": "Actual /pand/items does not advertise resultType; preflight resultType=hits returned HTTP 400. No numberMatched returned in samples. Exhaustive pagination is not an independent national total check.",
        "raw_cache_policy": "Only exact-city-selected original features/properties and pagination metadata stored; outside-city candidate geometries/properties discarded; full HTTP response SHA-256 recorded",
        "all_source_properties_retained": True, "geometries_clipped_buffered_or_modified": False, "all_statuses_retained": True, "multipurpose_preserved": True,
        "verblijfsobject_downloaded": False, "verblijfsobject_reason": "Pand already supplies aggregate gebruiksdoel, aantal_verblijfsobjecten and relation URI arrays; sufficient for multi-label building-use classification. Unit-level areas/statuses are not supplied here.",
        "temporal_limits": "BAG is a live 2026 snapshot, not reconstructed CBS 2025 stock. documentdatum is not a snapshot date. Flood source directory/SLD suggests 2026 but exact per-tile terrain/model vintage is not established by TIFF metadata.",
        "protected_input_hashes": original_hashes, "protected_inputs_unchanged": current_hashes == original_hashes,
        "dependencies": {name: importlib.metadata.version(name) for name in ["requests", "geopandas", "shapely", "pandas", "numpy", "pyogrio", "pyproj", "rasterio", "matplotlib"]},
        "python": platform.python_version(), "script_sha256": sha256(Path(__file__)),
        "sources": [BASE, BASE + "/api?f=json", BASE + "/collections/pand?f=json", BASE + "/collections/pand/schema?f=json", BASE + "/collections/pand/queryables?f=json", "https://www.kadaster.nl/zakelijk/producten/adressen-en-gebouwen/bag-ogc-api-s", "https://catalogus.kadaster.nl/bag/nl/page/Status"],
        "scope_not_performed": ["building flood exposure", "building buffers", "hazard pixel sampling", "composite risk indices", "notebook execution or edits"],
    }
    dump_json(out / "request_log.json", client.request_log)
    provenance["output_hashes"] = {p.name: sha256(p) for p in [gpkg, out / "field_dictionary.csv", out / "validation_details.json", out / "building_coverage_check.png"]}
    dump_json(out / "provenance.json", provenance)
    lines = ["Amsterdam BAG Pand 数据获取与质量验证报告", "", "一、范围与方法", f"下载完成（纽约）：{provenance['download_local_time']}", f"API：{BASE}", f"Pand collection updated：{metadata_version}；前后未改变。",
             f"CBS 市界：GM0363，两条水陆记录求并集；{len(tiles)} 个 5 km 分块空间查询，市界未覆盖面积 {uncovered:.12g} m²。",
             "保留与市界相交的完整轮廓，包括跨界和仅相接对象；没有裁切或设置缓冲。没有按状态、用途或年份删除。",
             "二、分页完整性", f"共 {sum(s['pages'] for _, s in downloaded)} 个下载页；每个查询均读至 next 链接消失。",
             f"跨分块重复 {duplicates} 条（完全一致后按 PDOK UUID 合并）；单查询分页重复 0；冲突 0。",
             "接口没有独立 total/numberMatched；不能宣称与服务器独立总数一致。四个区域另行重新分页查询核对 ID 集合。",
             "三、规模与几何", f"总记录 {len(gdf)}；唯一 BAG ID {quality['unique_bag_ids']}；唯一 PDOK UUID {quality['unique_pdok_ids']}。",
             f"CRS {gdf.crs}；范围 {quality['bounds']}；类型 {quality['geometry_types']}。",
             f"空几何 {quality['null_geometry']}；空对象 {quality['empty_geometry']}；无效几何 {quality['invalid_geometry']}。",
             f"面积分位数（m²）：{quality['area_m2_quantiles']}", f"面积 <1 m²：{quality['area_below_1_m2']}；>100000 m²：{quality['area_above_100000_m2']}。仅人工核查标记，未删除。",
             "四、状态分布与建议"]
    for status, count in quality["status_counts"].items():
        lines.append(f"{status}: {count}；{status_advice(status)}")
    lines += ["五、建造年份", f"最小 {quality['bouwjaar_min']}；最大 {quality['bouwjaar_max']}；分布 {year_bins}",
              f"小于1000年 {quality['bouwjaar_below_1000']}；未来年 {quality['bouwjaar_future']}；并非全部可判定为错误，需结合规划/在建状态。",
              "六、用途与关系", f"用途成员统计（多用途重复计入各用途）：{dict(usages.most_common())}", f"多用途建筑：{quality['multi_use_buildings']}。",
              f"缺用途且0使用单元：{quality['missing_usage_with_zero_vbo']}；缺用途且有使用单元：{quality['missing_usage_with_positive_vbo']}。",
              f"关系数组长度与 aantal_verblijfsobjecten 不同：{quality['relation_count_mismatch']}。",
              "保留原始逗号分隔用途、关系JSON、全部原始properties JSON；不把无用途建筑归为住宅/工业。Pand用途已由VBO汇总，本阶段不额外下载VBO。",
              "七、关键字段缺失"]
    for key, value in missing.items():
        lines.append(f"{key}: null {value['null']} ({value['null_pct']:.4f}%)；空字符串 {value['blank']}；空数组 {value['empty_array']}")
    lines += ["八、空间覆盖", f"完整位于市界 {quality['city_fully_covered']}；跨界或接边 {quality['city_cross_boundary_or_touch']}；仅接边 {quality['touch_only']}。",
              f"Buurt 无匹配 {quality['buurt_unmatched']}；跨多个Buurt {quality['buurt_multiple_matches']}；不强制唯一归属。",
              f"非水体Buurt零建筑：{quality['land_buurten_with_zero_buildings']}", f"Weesp 相交建筑 {quality['weesp_buildings']}；采用的Wijk代码 {quality['weesp_wijk_codes']}。"]
    for name, value in sample_checks.items():
        lines.append(f"{name}: 独立API {value['fresh_api_unique']}，下载集合 {value['download_unique']}，ID集合一致={value['identical']}。")
    for item in empty_buurt_checks:
        lines.append(f"零建筑区域独立API复查 {item['buurtcode']} {item['buurtnaam']}：{item['fresh_exact_buurt_count']} 个。")
    lines.append("建造年份核查清单：construction_year_review.csv；原值全部保留。Pand buiten gebruik 本次未返回（0）。")
    lines += ["九、栅格与时间兼容", f"{raster_info}",
              "矢量顶点不需要落在0.5m格网上；本阶段只核对坐标系和外包范围，没有读取水深像元、重采样或计算暴露。",
              "BAG是2026动态快照，CBS是2025区划/人口；洪水数据目录/SLD指向2026，但地形及模型精确时点未核实。BAG文书日期不是统一观测时点。",
              "十、适用性与限制", "可作为后续Building Exposure Analysis的完整轮廓输入；正式分析前需确定状态基准、处理少量质量标记，并明确洪水NoData/时间差异。",
              "Pand不等于单套住房、户数、人口或层数；不含建筑入口高程、首层高度、损失函数、单位用途面积。若需要这些信息再补充VBO或其他数据。",
              "空间查询无法找出没有任何几何的全市建筑，因此空几何统计仅针对空间接口实际返回/所选数据，不证明全国源库无缺失。",
              "接口为每日更新服务，没有事务快照或历史datetime查询保证；本次前后collection更新时间相同。",
              "四区复查证明这些查询结果集一致，不能代替独立权威建筑总数核验。",
              "所有受保护既有文件SHA-256前后相同；没有修改notebook、CBS、洪水文件或原分析框架。",
              "详细字段见field_dictionary.csv；完整统计见validation_details.json；请求与来源见provenance.json/request_log.json；图见building_coverage_check.png。"]
    (out / "validation_report.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("SUCCESS", json.dumps({"total": len(gdf), "statuses": quality["status_counts"], "multi_use": quality["multi_use_buildings"], "weesp": quality["weesp_buildings"], "output": str(gpkg)}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
