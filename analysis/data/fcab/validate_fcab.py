"""Read-only validation of project inputs; writes only beside this script.
No exposure model, buffer, composite index, notebook execution or input edits.
"""
from pathlib import Path
import sys,json,hashlib,datetime,platform
import numpy as np
import pandas as pd
import geopandas as gpd
import shapely
import rasterio
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from download_fcab import digest, save_json

sys.stdout.reconfigure(encoding="utf-8")
pd.options.mode.string_storage="python"
OUT=Path(__file__).resolve().parent
ROOT=OUT.parents[1]
ACTIVE=["Pand in gebruik","Pand in gebruik (niet ingemeten)","Verbouwing pand","Sloopvergunning verleend"]
CLASSES=["0 tot 2 cm","2 tot 10 cm","10 tot 15 cm","15 tot 20 cm","20 tot 30 cm","meer dan 30 cm","Onbekend"]
LABELS=["No problematic depth","Very low","Low","Medium","High","Very high","Unknown"]
COLORS=["#eeeeee","#ffef9c","#ffc54d","#ff8c53","#ed4938","#b81227","#929292"]

def table(df,name): df.to_csv(OUT/name,index=False,encoding="utf-8-sig")

def ownership(g,land):
    pairs=g[["geometry"]].sjoin(land[["buurtcode","geometry"]],predicate="intersects")
    pairs["fcab_index"]=pairs.index
    pairs["overlap_m2"]=shapely.area(shapely.intersection(shapely.make_valid(g.geometry.array[pairs.index]),land.geometry.array[pairs.index_right.to_numpy()]))
    pairs=pairs[pairs.overlap_m2>0]
    counts=pairs.groupby("fcab_index").size()
    own=pairs.sort_values(["fcab_index","overlap_m2","buurtcode"],ascending=[True,False,True]).drop_duplicates("fcab_index").set_index("fcab_index")
    return own,counts

def main():
    (OUT/"figures").mkdir(exist_ok=True)
    g=gpd.read_file(OUT/"amsterdam_fcab.gpkg",layer="fcab")
    b=gpd.read_file(ROOT/"data/bag/amsterdam_panden.gpkg",columns=["identificatie","status","bouwjaar","aantal_verblijfsobjecten","gebruiksdoel","qa_intersects_weesp"])
    buurten=gpd.read_file(ROOT/"data/cbs/amsterdam_buurten_2025.gpkg",columns=["buurtcode","buurtnaam","wijkcode","water"])
    land=buurten[buurten.water=="NEE"].reset_index(drop=True)
    assert len(b)==211539 and len(land)==517
    assert b.identificatie.is_unique and g.identificatie_bag.is_unique
    g["score_valid"]=g.waterdiepte_klasse.isin(CLASSES[:-1]) & g.waterdiepte_p99.notna() & (g.waterdiepte_p99>=0)
    g["score_high_or_very_high"]=g.score_valid & g.waterdiepte_klasse.isin(CLASSES[4:6])
    g["score_state"]=np.where(g.score_valid,"valid_score",np.where(g.waterdiepte_klasse.eq("Onbekend"),"published_unknown","missing_or_invalid_attributes"))
    own,pair_counts=ownership(g,land)
    g["fcab_owner_buurtcode"]=g.index.map(own.buurtcode)
    table(g.drop(columns="geometry"),"fcab_attributes_and_buurt.csv.gz")
    bagattrs=b.drop(columns="geometry").rename(columns={"bouwjaar":"bag_bouwjaar"})
    m=bagattrs.merge(g.drop(columns="geometry"),left_on="identificatie",right_on="identificatie_bag",how="left",validate="one_to_one",indicator=True)
    m["fcab_match"]=m._merge.eq("both");m=m.drop(columns="_merge")
    m["existing_building"]=m.status.isin(ACTIVE)
    m["current_vbo_eligible"]=m.aantal_verblijfsobjecten.ge(1)
    m["coverage_state"]=np.select([m.fcab_match & m.score_state.eq("valid_score"),m.fcab_match & m.score_state.eq("published_unknown"),m.fcab_match,~m.current_vbo_eligible],
                                 ["valid_score","published_unknown","missing_or_invalid_attributes","not_matched_current_zero_vbo"],default="not_matched_current_positive_vbo")
    assignments=pd.read_csv(ROOT/"data/building_exposure_test/building_buurt_assignment.csv.gz",dtype={"identificatie":str,"owner_buurtcode":str})
    m=m.merge(assignments[["identificatie","owner_buurtcode"]],on="identificatie",how="left",validate="one_to_one")
    table(m,"bag_fcab_match.csv.gz")
    table(m.groupby(["status","current_vbo_eligible","coverage_state"],dropna=False).size().reset_index(name="count"),"bag_match_by_status.csv")
    table(g.groupby(["waterdiepte_klasse","score_state"],dropna=False).agg(count=("identificatie_bag","size"),p99_min=("waterdiepte_p99","min"),p99_max=("waterdiepte_p99","max")).reset_index(),"class_distribution.csv")
    table(g.isna().mean().mul(100).rename("missing_pct").rename_axis("field").reset_index(),"field_missingness.csv")
    table(g.loc[~g.identificatie_bag.isin(b.identificatie)].drop(columns="geometry"),"fcab_ids_not_in_current_bag.csv")
    unknown=g[g.waterdiepte_klasse.eq("Onbekend")].copy()
    unknown["year_gt_ahn"]=unknown.bouwjaar>unknown.ahn_invliegjaar
    unknown["year_eq_ahn"]=unknown.bouwjaar==unknown.ahn_invliegjaar
    table(unknown.drop(columns="geometry"),"published_unknown_records.csv")
    valid=g[g.score_valid]
    year_relation=lambda x:{"bouwjaar_gt_ahn":int((x.bouwjaar>x.ahn_invliegjaar).sum()),"bouwjaar_eq_ahn":int((x.bouwjaar==x.ahn_invliegjaar).sum()),"bouwjaar_lt_ahn":int((x.bouwjaar<x.ahn_invliegjaar).sum()),"missing_year":int((x.bouwjaar.isna()|x.ahn_invliegjaar.isna()).sum())}
    # Unique native FCAB geometry ownership. This is a coverage table, not a priority index.
    counts=g.groupby(["fcab_owner_buurtcode","waterdiepte_klasse"],dropna=False).size().unstack(fill_value=0).reindex(columns=CLASSES,fill_value=0)
    counts=land[["buurtcode","buurtnaam","wijkcode"]].merge(counts,left_on="buurtcode",right_index=True,how="left").fillna({c:0 for c in CLASSES})
    table(counts,"buurt_fcab_class_counts.csv")
    current=m[m.existing_building].copy()
    coverage=current.groupby(["owner_buurtcode","coverage_state"],dropna=False).size().unstack(fill_value=0).reset_index()
    table(coverage,"buurt_current_building_coverage.csv")
    # Compare published scores with existing saved 2m /20cm /1m² method-test results.
    z=pd.read_csv(ROOT/"data/building_exposure_test/test_zone_statistics.csv.gz",dtype={"identificatie":str})
    z=z[z.distance_m.eq(2)].copy()
    z["previous_state"]=np.where(z.wet_area_20cm_m2>=1-1e-9,"exposed",np.where(z.wet_area_20cm_m2+z.missing_area_m2<1-1e-9,"not_exposed","unknown"))
    z=z.merge(m[["identificatie","fcab_match","coverage_state","waterdiepte_klasse","waterdiepte_p99","current_vbo_eligible","score_high_or_very_high"]],on="identificatie",how="left",validate="one_to_one")
    table(z,"eight_buurt_building_comparison.csv.gz")
    table(z.groupby(["previous_state","coverage_state","waterdiepte_klasse"],dropna=False).size().reset_index(name="count"),"eight_buurt_state_crosstab.csv")
    reference=pd.read_csv(ROOT/"data/building_exposure_test/reference_community_results.csv")
    results=[]
    for code,s in z.groupby("buurtcode"):
        ref=reference[reference.buurtcode==code].iloc[0]
        scored=s.coverage_state.eq("valid_score");common=s[scored]
        high=common.score_high_or_very_high.eq(True)
        row=dict(buurtcode=code,buurtnaam=ref.buurtnaam,total_buildings=len(s),previous_confirmed_exposed=int(s.previous_state.eq("exposed").sum()),previous_unknown=int(s.previous_state.eq("unknown").sum()),previous_confirmed_lower_pct=ref.building_exposure_rate_pct,fcab_matched=int(s.fcab_match.eq(True).sum()),fcab_valid=int(scored.sum()),fcab_published_unknown=int(s.coverage_state.eq("published_unknown").sum()),fcab_not_matched=int(s.fcab_match.eq(False).sum()),fcab_high_or_very_high=int(high.sum()),fcab_high_pct_among_valid=100*high.mean() if len(common) else None,fcab_high_pct_all_buildings=100*high.sum()/len(s),previous_exposed_common_valid=int(common.previous_state.eq("exposed").sum()),previous_unknown_common_valid=int(common.previous_state.eq("unknown").sum()),previous_confirmed_pct_common_valid=100*common.previous_state.eq("exposed").mean() if len(common) else None)
        results.append(row)
    comparison=pd.DataFrame(results)
    comparison["previous_lower_rank"]=comparison.previous_confirmed_lower_pct.rank(ascending=False,method="min")
    comparison["fcab_high_rank_valid_denominator"]=comparison.fcab_high_pct_among_valid.rank(ascending=False,method="min")
    comparison["previous_common_valid_rank"]=comparison.previous_confirmed_pct_common_valid.rank(ascending=False,method="min")
    table(comparison,"eight_buurt_comparison.csv")
    # BAG usage is an enrichment, not an original FCAB property. Multi-use memberships overlap.
    uses=m[m.fcab_match & m.existing_building].assign(use_membership=lambda d:d.gebruiksdoel.fillna("(missing BAG use)").str.split(",")).explode("use_membership")
    uses["use_membership"]=uses.use_membership.str.strip()
    table(uses.groupby(["use_membership","waterdiepte_klasse"],dropna=False).size().reset_index(name="count"),"existing_matched_by_use_nonadditive.csv")
    # Compare geometry versions for matched IDs; do not replace either source geometry.
    ix=pd.Series(b.index,index=b.identificatie).reindex(g.identificatie_bag)
    ok=ix.notna().to_numpy(); left=g.geometry.array[ok];right=b.geometry.array[ix[ok].astype(int).to_numpy()]
    ia=shapely.area(shapely.intersection(shapely.make_valid(left),right));ua=shapely.area(shapely.union(shapely.make_valid(left),right));iou=ia/ua
    geometry_flags=g.loc[ok].drop(columns="geometry").copy()
    geometry_flags["current_bag_status"]=b.status.iloc[ix[ok].astype(int).to_numpy()].to_numpy()
    geometry_flags["intersection_area_m2"]=ia
    geometry_flags["iou"]=iou
    table(geometry_flags[geometry_flags.iou<.9],"geometry_version_flags.csv")
    geometry_match={"matched":int(ok.sum()),"exact_coordinate_equality":int(shapely.equals_exact(left,right,tolerance=0).sum()),"topologically_equal":int(shapely.equals(left,right).sum()),"iou_median":float(np.median(iou)),"iou_below_0_9":int((iou<.9).sum()),"zero_overlap":int((ia==0).sum())}
    raster_path=ROOT/"Amsterdam_python-selected/data/processed/pluvial_70mm_1h_amsterdam.tif"
    raster_meta={}
    for path in [raster_path,*sorted((ROOT/"Amsterdam_python-selected/data/raw/pluvial_2026").glob("*.tif"))]:
        with rasterio.open(path) as ds:
            raster_meta[str(path.relative_to(ROOT))]={"crs":str(ds.crs),"width":ds.width,"height":ds.height,"bounds":list(ds.bounds),"resolution":list(ds.res),"transform":list(ds.transform),"nodata":ds.nodata,"dtype":ds.dtypes,"units":ds.units,"scales":ds.scales,"offsets":ds.offsets,"tags":ds.tags(),"band_tags":ds.tags(1),"mask_flags":[str(x) for x in ds.mask_flag_enums[0]],"files":ds.files}
    save_json(OUT/"metadata/raster_metadata.json",raster_meta)
    model=gpd.read_file(OUT/"sources/metadata_waterdiepte_bij_korte_extreme_regen.gpkg")
    city=gpd.read_file(ROOT/"data/cbs/amsterdam_gemeenten_2025.gpkg").geometry.union_all()
    model_city=model[shapely.area(shapely.intersection(model.geometry.array,city))>0].copy()
    model_city["city_overlap_m2"]=shapely.area(shapely.intersection(model_city.geometry.array,city))
    table(model_city.drop(columns="geometry"),"metadata/amsterdam_model_metadata.csv")
    def scope(s):return {"total":len(s),"matched":int(s.fcab_match.sum()),"match_pct":float(100*s.fcab_match.mean()),"states":s.coverage_state.value_counts().to_dict()}
    # QA scatter map with all original geometries; no basemap or pixel/color data extraction.
    fig,ax=plt.subplots(figsize=(11,8))
    buurten.boundary.plot(ax=ax,color="#8c8c8c",linewidth=.2)
    city_g=gpd.GeoSeries([city],crs=28992);city_g.boundary.plot(ax=ax,color="black",linewidth=.7)
    for cls,label,color in zip(CLASSES,LABELS,COLORS):
        s=g[g.waterdiepte_klasse.eq(cls)]
        if len(s):s.plot(ax=ax,color=color,linewidth=0)
        ax.scatter([],[],color=color,label=f"{label} (n={len(s):,})",s=30,edgecolor="#999999",linewidth=.3)
    ax.legend(loc="lower left",fontsize=8);ax.set_aspect("equal");ax.set_title("Published FCAB scores: Amsterdam including Weesp\n20260806 layer; whole footprints; EPSG:28992");ax.set_xlabel("RD easting (m)");ax.set_ylabel("RD northing (m)");fig.tight_layout();fig.savefig(OUT/"figures/fcab_coverage.png",dpi=170);plt.close(fig)
    fig,ax=plt.subplots(figsize=(11,5));x=np.arange(len(comparison));w=.36
    ax.bar(x-w/2,comparison.previous_confirmed_pct_common_valid,w,label="Previous confirmed exposure: 2m /20cm /1m²",color="#267fb1")
    ax.bar(x+w/2,comparison.fcab_high_pct_among_valid,w,label="Published FCAB high + very high",color="#d95f45")
    ax.set_xticks(x,comparison.buurtnaam,rotation=25,ha="right");ax.set_ylabel("% of common FCAB-valid buildings");ax.legend(fontsize=8);ax.set_title("Method comparison: different spatial/statistical definitions\nPrevious unknowns retained; shared underlying model is not independent validation");fig.tight_layout();fig.savefig(OUT/"figures/eight_buurt_comparison.png",dpi=170);plt.close(fig)
    protected=json.loads((OUT/"metadata/protected_inputs.json").read_text(encoding="utf-8"))
    unchanged={name:digest(ROOT/name)==meta["sha256"] for name,meta in protected.items()}
    assert all(unchanged.values()),"Protected inputs changed"
    roundtrip=gpd.read_file(OUT/"amsterdam_fcab.gpkg")
    assert len(roundtrip)==len(g) and roundtrip.identificatie_bag.equals(g.identificatie_bag)
    a=g.geometry.area
    summary={"verified_at_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),"fcab_count":len(g),"fcab_unique_bag_ids":g.identificatie_bag.nunique(),"crs":str(g.crs),"bounds":g.total_bounds.tolist(),"geometry_types":g.geom_type.value_counts().to_dict(),"empty_geometry":int(g.is_empty.sum()),"null_geometry":int(g.geometry.isna().sum()),"invalid_geometry":int((~g.is_valid).sum()),"area_m2_quantiles":a.quantile([0,.01,.5,.99,1]).to_dict(),"area_below_1m2":int((a<1).sum()),"area_above_100000m2":int((a>100000).sum()),"class_counts":g.waterdiepte_klasse.value_counts(dropna=False).to_dict(),"missing_pct":g.isna().mean().mul(100).to_dict(),"p99_negative":int((g.waterdiepte_p99<0).sum()),"valid_low_class_zero_p99":int((g.waterdiepte_klasse.eq(CLASSES[0]) & g.waterdiepte_p99.eq(0)).sum()),"valid_low_class_positive_p99":int((g.waterdiepte_klasse.eq(CLASSES[0]) & g.waterdiepte_p99.gt(0)).sum()),"unknown_year_relations":year_relation(unknown),"valid_year_relations":year_relation(valid),"unknown_with_nonnull_depth":int(unknown.waterdiepte_p99.notna().sum()),"unknown_with_positive_depth":int(unknown.waterdiepte_p99.gt(0).sum()),"bag_all":scope(m),"bag_existing":scope(current),"bag_existing_positive_vbo":scope(current[current.current_vbo_eligible]),"bag_existing_zero_vbo":scope(current[~current.current_vbo_eligible]),"bag_weesp_existing":scope(current[current.qa_intersects_weesp]),"fcab_not_in_current_bag":int((~g.identificatie_bag.isin(b.identificatie)).sum()),"fcab_native_buurt_assigned":int(g.fcab_owner_buurtcode.notna().sum()),"fcab_native_buurt_unassigned":int(g.fcab_owner_buurtcode.isna().sum()),"fcab_native_multibuurt":int((pair_counts>1).sum()),"nonwater_buurten_with_fcab":int(g.fcab_owner_buurtcode.nunique()),"nonwater_buurten_without_fcab":land.loc[~land.buurtcode.isin(g.fcab_owner_buurtcode),["buurtcode","buurtnaam"]].to_dict("records"),"current_vs_native_owner_differences":int((m.fcab_match & m.owner_buurtcode.notna() & m.fcab_owner_buurtcode.notna() & m.owner_buurtcode.ne(m.fcab_owner_buurtcode)).sum()),"geometry_version_comparison":geometry_match,"eight_buurt_total":len(z),"eight_buurt_previous_states":z.previous_state.value_counts().to_dict(),"eight_buurt_current_fcab_states":z.coverage_state.value_counts().to_dict(),"eight_buurt_previous_unknown_by_fcab":z[z.previous_state.eq("unknown")].coverage_state.value_counts().to_dict(),"eight_buurt_spearman_previous_lower_vs_fcab_valid":comparison.previous_lower_rank.corr(comparison.fcab_high_rank_valid_denominator,method="spearman"),"eight_buurt_spearman_common_valid":comparison.previous_common_valid_rank.corr(comparison.fcab_high_rank_valid_denominator,method="spearman"),"model_metadata_city_parts":len(model_city),"model_source_dates":model_city.peildatum_brondata.value_counts().to_dict(),"model_ahn5_percentages":model_city.ahn5_percentage.value_counts().to_dict(),"protected_inputs_unchanged":unchanged,"software":{"python":platform.python_version(),"geopandas":gpd.__version__,"shapely":shapely.__version__,"rasterio":rasterio.__version__,"pandas":pd.__version__}}
    save_json(OUT/"validation_summary.json",summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2,default=str),flush=True)

if __name__=="__main__": main()
