"""Download the published 2026 FCAB features; preserve raw WFS responses.

Run with the project's GIS Python. No notebook or pre-existing input is written.
The bbox is derived from BOTH CBS municipality records (land and water).
Local exact filtering retains whole footprints with positive city overlap.
Resume uses cached pages. Existing caches are never refreshed implicitly.
"""
from pathlib import Path
import sys, json, hashlib, datetime, time, argparse, zipfile, xml.etree.ElementTree as ET
import requests
import pandas as pd
import geopandas as gpd
import shapely
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

sys.stdout.reconfigure(encoding="utf-8")
pd.options.mode.string_storage = "python"
ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
BASE = "https://cas.cloud.sogelink.com/public/data/org/gws/YWFMLMWERURF/kea_public"
TYPE = "kea_public:nl_fcab_omgevingsscore_wateroverlast_v20260806"
SOURCES = {
    "official_data_access.html": "https://dutchclimaterisk.nl/hazards-data/water-related/acute/flood-pluvial-0/data-access/",
    "official_assumptions.html": "https://dutchclimaterisk.nl/hazards-data/water-related/acute/flood-pluvial-0/assumptions-limitations/",
    "portal.html": "https://www.klimaateffectatlas.nl/nl/download-data-waterdiepte-bij-hevige-neerslag",
    "portal_app.js": "https://kea-downloadportal.cas-platform.nl/_app/immutable/nodes/2.DXMxnk18.js",
    "wfs_capabilities.xml": BASE + "/wfs?service=WFS&version=2.0.0&request=GetCapabilities",
    "fcab_schema.xsd": BASE + "/wfs?service=WFS&version=2.0.0&request=DescribeFeatureType&typeNames=" + TYPE,
    "fcab_styles.xml": BASE + "/wms?service=WMS&version=1.1.1&request=GetStyles&layers=" + TYPE,
    "official_story.json": "https://www.arcgis.com/sharing/rest/content/items/b4441896915d4c109dba95cb979efff0/data?f=json",
    "model_metadata.zip": "https://www.klimaateffectatlas.nl/l/nl/library/download/urn:uuid:d01498d1-0c17-4996-b49d-93ffe622df30/metadata_waterdiepte_bij_korte_extreme_regen+%281%29.zip?format=save_to_disk",
    "water_depth_technical_documentation.pdf": "https://www.klimaateffectatlas.nl/l/nl/library/download/urn:uuid:da935ee3-0fdc-46cb-82b0-da012faec5d8/waterdiepte+bij+extreme+regen+-+technische+documentatie.pdf?format=save_to_disk",
    "0c740e84-a48f-4684-aaf1-0b4a6c4eef76.jpeg": "https://www.arcgis.com/sharing/rest/content/items/b4441896915d4c109dba95cb979efff0/resources/0c740e84-a48f-4684-aaf1-0b4a6c4eef76.jpeg",
    "original_download_styling.sld": "https://kea-nl-wateroverlast.nbg1.your-objectstorage.com/waterdiepte_hevige_neerslag/waterdiepte_70mm_1h/fcab_omgevingsscore_wateroverlast/nl_fcab_omgevingsscore_wateroverlast_v20260806_styling.sld",
}
API="https://api.cas-platform.com/download-api"
API_SOURCES={
    "download_api_datasets.json":API+"/datasets",
    "download_api_openapi_json.json":API+"/openapi.json",
    "fcab_dataset_details.json":API+"/datasets/wateroverlast/waterdiepte_hevige_neerslag/waterdiepte_70mm_1h/fcab_omgevingsscore_wateroverlast",
    "waterdepth_dataset_details.json":API+"/datasets/wateroverlast/waterdiepte_hevige_neerslag/waterdiepte_70mm_1h/waterdiepte",
    "portal_municipality_tiles.csv":"https://kea-downloadportal.cas-platform.nl/nederland_tegels_waterdieptekaarten_bestuurlijke_gebieden.csv",
}

def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(8*1024*1024), b""): h.update(b)
    return h.hexdigest()

def save_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

def fetch_sources(session):
    errors=[]; manifest=[]
    for folder,urls in [("sources",SOURCES),("metadata",API_SOURCES)]:
        (OUT/folder).mkdir(exist_ok=True,parents=True)
        for name,url in urls.items():
            path=OUT/folder/name
            if not path.exists():
                try:
                    r=session.get(url,timeout=60);r.raise_for_status();path.write_bytes(r.content)
                except requests.RequestException as exc:
                    errors.append({"file":str(path.relative_to(OUT)),"url":url,"error":str(exc)})
                    continue
            manifest.append({"file":str(path.relative_to(OUT)),"url":url,"bytes":path.stat().st_size,"sha256":digest(path),"local_write_time_utc":datetime.datetime.fromtimestamp(path.stat().st_mtime,datetime.timezone.utc).isoformat()})
    path=OUT/"sources/metadata_waterdiepte_bij_korte_extreme_regen.gpkg"
    if not path.exists() and (OUT/"sources/model_metadata.zip").exists():
        with zipfile.ZipFile(OUT/"sources/model_metadata.zip") as z:
            # Extract only this known, flat name; never arbitrary paths from ZIP.
            path.write_bytes(z.read("metadata_waterdiepte_bij_korte_extreme_regen.gpkg"))
    save_json(OUT/"metadata/source_fetch_errors.json",errors)
    save_json(OUT/"metadata/source_download_manifest.json",manifest)

def main():
    for d in ["raw/wfs_pages", "metadata", "sources"]: (OUT/d).mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=Retry(total=5, backoff_factor=1, status_forcelist=[429,500,502,503,504])))
    inputs = [ROOT/"data/bag/amsterdam_panden.gpkg", ROOT/"data/cbs/amsterdam_gemeenten_2025.gpkg",
              ROOT/"data/cbs/amsterdam_buurten_2025.gpkg", ROOT/"02_building_exposure_test.ipynb",
              ROOT/"Amsterdam_python-selected/01_flood_hazard_analysis.ipynb",
              ROOT/"Amsterdam_python-selected/data/processed/pluvial_70mm_1h_amsterdam.tif",
              ROOT/"data/building_exposure_test/reference_community_results.csv",
              ROOT/"data/building_exposure_test/test_zone_statistics.csv.gz"]
    manifest_path = OUT/"metadata/protected_inputs.json"
    if not manifest_path.exists():
        save_json(manifest_path, {str(p.relative_to(ROOT)): {"sha256":digest(p),"bytes":p.stat().st_size} for p in inputs if p.exists()})
    city_records = gpd.read_file(inputs[1])
    assert city_records.crs.to_epsg() == 28992 and len(city_records) == 2
    assert city_records.gemeentecode.eq("GM0363").all()
    city = city_records.geometry.union_all()
    bbox = ",".join(format(v,".9f") for v in city.bounds) + ",EPSG:28992"
    params = dict(service="WFS",version="2.0.0",request="GetFeature",typeNames=TYPE,
                  srsName="EPSG:28992",bbox=bbox)
    def hits():
        r=session.get(BASE+"/wfs",params={**params,"resultType":"hits"},timeout=120);r.raise_for_status()
        return int(ET.fromstring(r.content).attrib["numberMatched"]),r
    expected,r=hits(); (OUT/"metadata/wfs_hits_before.xml").write_bytes(r.content)
    print("bbox expected",expected,flush=True)
    start=0; rows=[]; log=[]; ids=[]; fids=[]
    next_url=None
    while start < expected:
        path=OUT/"raw/wfs_pages"/f"start_{start:09d}.geojson"
        request_params={**params,"outputFormat":"application/json","count":5000,"startIndex":start,"sortBy":"identificatie_bag A"}
        url=requests.Request("GET",BASE+"/wfs",params=request_params).prepare().url if next_url is None else next_url
        if path.exists(): raw=path.read_bytes(); cached=True
        else:
            resp=session.get(url,timeout=180);resp.raise_for_status();raw=resp.content
            j=resp.json();assert j.get("type")=="FeatureCollection",str(j)[:500]
            path.write_bytes(raw); cached=False
        j=json.loads(raw)
        features=j["features"]
        assert j["numberMatched"]==expected and j["numberReturned"]==len(features) and features
        for f in features:
            ids.append(f["properties"]["identificatie_bag"]);fids.append(f["id"])
        gf=gpd.GeoDataFrame.from_features(features,crs=28992)
        # Original raw features remain untouched. Whole source polygons are kept.
        pos=shapely.area(shapely.intersection(shapely.make_valid(gf.geometry.array),city))>0
        keep=gf.loc[pos].copy()
        keep["wfs_feature_id"]=[f["id"] for f,k in zip(features,pos) if k]
        rows.append(keep)
        log.append({"start_index":start,"returned":len(features),"city_positive_overlap":int(pos.sum()),
                    "number_matched":j["numberMatched"],"timestamp":j.get("timeStamp"),"url":url,
                    "file":str(path.relative_to(OUT)),"sha256":hashlib.sha256(raw).hexdigest(),"cached":cached})
        start += len(features)
        links=[l["href"] for l in j.get("links",[]) if l.get("rel")=="next"]
        next_url=links[0] if links else None
        print("downloaded",start,"/",expected,"city cumulative",sum(x["city_positive_overlap"] for x in log),flush=True)
    after,r=hits();(OUT/"metadata/wfs_hits_after.xml").write_bytes(r.content)
    assert start==expected==after
    assert len(set(fids))==len(fids),"Duplicate source features across pages"
    assert len(set(ids))==len(ids),"Duplicate BAG IDs across pages"
    assert ids==sorted(ids),"Non-monotonic pagination"
    g=gpd.GeoDataFrame(pd.concat(rows,ignore_index=True),crs=28992)
    g["identificatie_bag"]=g.identificatie_bag.astype("string")
    g.to_file(OUT/"amsterdam_fcab.gpkg",layer="fcab",driver="GPKG")
    save_json(OUT/"metadata/request_log.json",log)
    save_json(OUT/"provenance.json",{
        "retrieved_utc":datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "service":BASE+"/wfs","type_name":TYPE,"version_in_layer_name":"20260806",
        "bbox_epsg28992":list(city.bounds),"selection":"positive area overlap with union of both CBS GM0363 land/water records; whole footprints, no clipping",
        "pagination":{"count_requested":5000,"total_before":expected,"total_after":after,"downloaded":start,"unique_ids":len(set(ids)),"unique_feature_ids":len(set(fids)),"bag_ids_monotonic":ids==sorted(ids),"pages":len(log)},
        "city_count":len(g),"license":{"name":"CC BY 4.0","attribution":"Klimaateffectatlas, 2026","evidence":"official download portal, archived sources/portal_app.js"},
        "source_urls":SOURCES,"notes":["WFS is live, not a transactional snapshot: matching before/after counts and monotonic unique IDs reduce, but cannot eliminate, concurrent-edit risk.","Raw bbox candidate responses retained unchanged; final GeoPackage contains only exact city selection.","Score is building environment exposure, not damage, vulnerability, risk, or adaptation priority."]})
    fetch_sources(session)
    print("DONE exact city",len(g),"classes",g.waterdiepte_klasse.value_counts(dropna=False).to_dict(),flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources-only",action="store_true",help="Fetch missing public documentation without rebuilding the downloaded vector")
    args=parser.parse_args()
    if args.sources_only: fetch_sources(requests.Session())
    else: main()
