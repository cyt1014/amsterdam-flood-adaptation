"""Fetch only Amsterdam from PDOK CBS Wijken en Buurten 2025.

Python 3.11+; pip install requests geopandas pyogrio pandas shapely pyproj
Run: python fetch_cbs_2025_amsterdam.py
Notebook reuse:
    from fetch_cbs_2025_amsterdam import acquire_cbs
    result = acquire_cbs(Path("a_new_output_directory"))

All feature requests use a SERVER-SIDE gemeentecode=GM0363 filter, including
pagination. All original properties, geometries, water records and negative
special values are retained. No risk analysis, aggregation or geometry repair
is performed. Existing GeoPackages are never overwritten.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

import geopandas as gpd
import pandas as pd
import pyogrio
import pyproj
import requests
import shapely
from requests.adapters import HTTPAdapter
from shapely.geometry import shape
from shapely.validation import explain_validity
from urllib3.util.retry import Retry


BASE_URL = "https://api.pdok.nl/cbs/wijken-en-buurten-2025/ogc/v1"
CRS_URI = "http://www.opengis.net/def/crs/EPSG/0/28992"
MUNICIPALITY = "GM0363"
COLLECTIONS = ("gemeenten", "wijken", "buurten")
DEFAULT_OUTPUT = Path(__file__).resolve().parent
DOC_BASE = "https://www.cbs.nl/nl-nl/longread/diversen/2025/toelichting-wijk-en-buurtkaart-2023-2024-en-2025"
DOC_URLS = {
    "cbs_field_definitions": DOC_BASE + "/5-beschrijving-kerncijfers",
    "cbs_special_values": DOC_BASE + "/3-definities-en-verklaring-van-bijzondere-waarden",
    "cbs_variable_availability": DOC_BASE + "/bijlage",
}
SPECIAL_CODES = {-99997: "保密或没有数据", -99995: "将在后续版本公布", -99991: "不再在该空间层级公布"}
FIELD_ZH = {
    "pdok_feature_id": "PDOK GeoJSON 顶层 feature.id，原样保留的来源 UUID",
    "gemeentecode": "市级行政代码，Amsterdam 为 GM0363",
    "gemeentenaam": "市名",
    "wijkcode": "统计分区代码；Amsterdam 可能含字母，须保留为字符串",
    "wijknaam": "统计分区名称",
    "buurtcode": "邻里代码；Amsterdam 可能含字母，须保留为字符串",
    "buurtnaam": "邻里名称",
    "jaar": "数据集／区划年份；不能单独证明所有变量的参考日期",
    "jrstatcode": "年份与行政统计代码的组合；陆地、水域记录可能共享该值",
    "water": "JA=较大水域；NEE=陆地区域（按 CBS 水陆划分）",
    "aantal_inwoners": "登记人口数",
    "mannen": "男性登记人口数",
    "vrouwen": "女性登记人口数",
    "bevolkingsdichtheid_inwoners_per_km2": "每平方公里陆地人口数",
    "aantal_huishoudens": "私人家庭数量；不是住房数量",
    "gemiddelde_huishoudsgrootte": "私人家庭平均人数",
    "percentage_eenpersoonshuishoudens": "私人家庭中单人家庭占比",
    "percentage_huishoudens_zonder_kinderen": "私人家庭中无子女多人家庭占比",
    "percentage_huishoudens_met_kinderen": "私人家庭中有子女家庭占比",
    "percentage_personen_0_tot_15_jaar": "0 至未满 15 岁人口占比",
    "percentage_personen_15_tot_25_jaar": "15 至未满 25 岁人口占比",
    "percentage_personen_25_tot_45_jaar": "25 至未满 45 岁人口占比",
    "percentage_personen_45_tot_65_jaar": "45 至未满 65 岁人口占比",
    "percentage_personen_65_jaar_en_ouder": "65 岁及以上人口占比",
    "percentage_ongehuwd": "未婚人口占比",
    "percentage_gehuwd": "已婚人口占比",
    "percentage_gescheid": "离婚人口占比；保留 API 原字段拼写",
    "percentage_verweduwd": "丧偶人口占比",
    "percentage_met_herkomstland_nederland": "来源国为荷兰的人口占比",
    "percentage_met_herkomstland_uit_europa_excl_nl": "来源国为欧洲其他国家的人口占比",
    "percentage_met_herkomstland_buiten_europa": "来源国为欧洲以外国家的人口占比",
    "percentage_geb_in_nl_met_herkomstland_nederland": "出生于荷兰且来源国为荷兰的人口占比",
    "perc_geb_in_nl_met_herkomstland_in_europa_ex_nl": "出生于荷兰且来源国为欧洲其他国家的人口占比",
    "perc_geb_in_nl_met_herkomstland_buiten_europa": "出生于荷兰且来源国为欧洲以外国家的人口占比",
    "perc_geb_buiten_nl_met_herkomstlnd_in_europa_ex_nl": "出生于荷兰以外且来源国为欧洲其他国家的人口占比",
    "perc_geb_buiten_nl_met_herkomstlnd_buiten_europa": "出生于荷兰以外且来源国为欧洲以外国家的人口占比",
    "indelingswijziging_wijken_en_buurten": "区划变化码：1=编码和边界不变，2=仅编码变化，3=边界变化",
    "omgevingsadressendichtheid": "周边地址密度；按各地址周围 1 公里范围计算后取区域均值",
    "stedelijkheid_adressen_per_km2": "城市化等级码 1—5；不是直接的地址密度值",
    "oppervlakte_land_in_ha": "陆地面积（整数公顷）",
    "oppervlakte_water_in_ha": "水域面积（整数公顷）",
    "oppervlakte_totaal_in_ha": "总面积（整数公顷）",
    "meest_voorkomende_postcode": "最常见四位邮政编码；字符串中的特殊码也保留",
    "dekkingspercentage": "最常见邮编覆盖率的等级码 1—6，不是直接百分比",
    "geometry": "来源多面几何；保持原坐标，不简化、不修复",
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")


class AppendixParser(HTMLParser):
    """Extract only the CBS variable/alias/availability table, not city data."""

    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        if tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join(self.cell))
            self.cell = None
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.cell is not None and data.strip():
            self.cell.append(data.strip())


def is_special(value):
    return str(value) in {str(n) for n in SPECIAL_CODES} or (
        isinstance(value, (int, float)) and value in SPECIAL_CODES
    )


def field_context(name):
    """Reference dates for the fields actually present; no invented income year."""
    if name in {"pdok_feature_id", "geometry"}:
        return "标识／空间", "米（geometry）" if name == "geometry" else "UUID", "2025 区划；接口更新时间另见 provenance.json"
    if name in {"jaar", "jrstatcode", "gemeentecode", "gemeentenaam", "wijkcode", "wijknaam", "buurtcode", "buurtnaam"}:
        return "区划标识", "年份" if name == "jaar" else "代码／名称", "2025"
    if name == "water":
        return "水陆分类", "JA / NEE", "2025 区划；API 明示水陆划分底图为 Bodemgebruik 2017"
    if name.startswith("oppervlakte_"):
        return "面积", "ha", "2025 区划面积；水陆底图 2017，不能称为 2025 实测土地覆盖"
    if name == "indelingswijziging_wijken_en_buurten":
        return "区划变化", "等级 1—3", "2025 与上一年度比较"
    if name in {"omgevingsadressendichtheid", "stedelijkheid_adressen_per_km2", "dekkingspercentage", "meest_voorkomende_postcode"}:
        unit = "地址/km²" if name == "omgevingsadressendichtheid" else "代码／等级"
        return "地址／城市化", unit, "2025-01-01；依据 CBS 变量定义和本记录 jaar=2025"
    if name in {"aantal_huishoudens", "gemiddelde_huishoudsgrootte"} or "huishoudens" in name:
        unit = "%" if name.startswith("percentage_") else "人/户" if name == "gemiddelde_huishoudsgrootte" else "户"
        return "家庭结构", unit, "2025-01-01；私人家庭，不等于住房存量"
    if name in {"aantal_inwoners", "mannen", "vrouwen", "bevolkingsdichtheid_inwoners_per_km2"} or name.startswith(("percentage_", "perc_")):
        unit = "%" if name.startswith(("percentage_", "perc_")) else "人/km²陆地" if name.startswith("bevolkingsdichtheid") else "人"
        return "人口／年龄／来源", unit, "2025-01-01；依据 CBS 人口定义和本记录 jaar=2025"
    return "其他", "尚未核实", "尚未核实；不得仅依据数据集名推断"


class Client:
    def __init__(self, out):
        self.out, self.log = out, []
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "MUSA5500-Amsterdam-CBS-acquisition/1.0", "Accept": "application/json"})
        retries = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504], allowed_methods=["GET"])
        self.session.mount("https://", HTTPAdapter(max_retries=retries))

    def get(self, url, params=None, feature_collection=None):
        if feature_collection:
            prepared = requests.Request("GET", url, params=params).prepare()
            parsed = urlparse(prepared.url)
            query = parse_qs(parsed.query)
            if parsed.netloc != "api.pdok.nl" or parsed.path.rstrip("/") != f"{urlparse(BASE_URL).path}/collections/{feature_collection}/items":
                raise RuntimeError("Refusing an unexpected feature URL")
            if query.get("gemeentecode") != [MUNICIPALITY] or query.get("crs") != [CRS_URI]:
                raise RuntimeError("Refusing a feature request without the Amsterdam and CRS filters")
        response = self.session.get(url, params=params, timeout=(15, 90))
        response.raise_for_status()
        self.log.append({"url": response.url, "retrieved_utc": utc_now(), "status": response.status_code,
                         "bytes": len(response.content), "content_crs": response.headers.get("Content-Crs"),
                         "last_modified": response.headers.get("Last-Modified"), "etag": response.headers.get("ETag"),
                         "sha256": hashlib.sha256(response.content).hexdigest(), "feature_collection": feature_collection})
        return response


def acquire_collection(client, collection, page_size, schema):
    features, page_info, seen_urls, seen_ids, matched_counts = [], [], set(), set(), set()
    url = f"{BASE_URL}/collections/{collection}/items"
    params = {"f": "json", "gemeentecode": MUNICIPALITY, "crs": CRS_URI, "limit": page_size}
    while url:
        response = client.get(url, params=params, feature_collection=collection)
        if response.url in seen_urls:
            raise RuntimeError("Pagination loop detected")
        seen_urls.add(response.url)
        if (response.headers.get("Content-Crs") or "").strip("<>") != CRS_URI:
            raise RuntimeError("Server did not confirm EPSG:28992")
        page = response.json()
        if page.get("type") != "FeatureCollection":
            raise RuntimeError("Expected FeatureCollection")
        batch = page.get("features", [])
        if page.get("numberReturned", len(batch)) != len(batch):
            raise RuntimeError("numberReturned does not match the payload")
        if isinstance(page.get("numberMatched"), int):
            matched_counts.add(page["numberMatched"])
        for feature in batch:
            props, fid = feature["properties"], feature.get("id")
            if props.get("gemeentecode") != MUNICIPALITY or props.get("gemeentenaam") != "Amsterdam":
                raise RuntimeError("Server filter returned a non-Amsterdam record; stopping")
            if props.get("jaar") != 2025:
                raise RuntimeError("Unexpected record year")
            if not fid or fid in seen_ids:
                raise RuntimeError("Missing or duplicate feature UUID across pages")
            seen_ids.add(fid)
        raw_name = f"{collection}_page_{len(page_info) + 1:03}.json"
        (client.out / "raw" / raw_name).write_bytes(response.content)
        features.extend(batch)
        page_info.append({"url": response.url, "returned": len(batch), "timestamp": page.get("timeStamp"),
                          "raw_file": "raw/" + raw_name, "number_matched": page.get("numberMatched")})
        next_links = [link["href"] for link in page.get("links", []) if link.get("rel") == "next"]
        if len(next_links) > 1:
            raise RuntimeError("Ambiguous pagination")
        url = urljoin(response.url, next_links[0]) if next_links else None
        params = None
        print(f"{collection}: page {len(page_info)}, cumulative {len(features)}", flush=True)
    if not features:
        raise RuntimeError(f"No Amsterdam records for {collection}")
    if matched_counts and matched_counts != {len(features)}:
        raise RuntimeError("Downloaded total does not match numberMatched")
    records, geoms = [], []
    for feature in features:
        record = dict(feature["properties"])
        if "pdok_feature_id" in record:
            raise RuntimeError("Provenance column would overwrite an original attribute")
        record["pdok_feature_id"] = feature["id"]
        records.append(record)
        geoms.append(shape(feature["geometry"]) if feature.get("geometry") else None)
    frame = pd.DataFrame(records)
    for field, definition in schema.get("properties", {}).items():
        if field in frame and definition.get("type") == "integer":
            frame[field] = pd.array(frame[field], dtype="Int64")
        elif field in frame and definition.get("type") == "number":
            frame[field] = pd.array(frame[field], dtype="Float64")
    frame = gpd.GeoDataFrame(frame, geometry=geoms, crs="EPSG:28992")
    original_fields = sorted({key for feature in features for key in feature["properties"]})
    expected_fields = set(schema["properties"]) - {"id", "geometry"}
    schema_missing = sorted(expected_fields - set(original_fields))
    if schema_missing:
        raise RuntimeError(f"API fields absent from payload: {schema_missing}")
    code_field = {"gemeenten": "gemeentecode", "wijken": "wijkcode", "buurten": "buurtcode"}[collection]
    check = {
        "collection": collection, "rows": len(frame), "original_attribute_count": len(original_fields),
        "original_attributes": original_fields, "saved_columns_including_geometry": len(frame.columns),
        "unique_regional_codes": int(frame[code_field].nunique()),
        "regional_code_field": code_field, "duplicate_regional_code_rows": int(frame[code_field].duplicated(keep=False).sum()),
        "duplicate_code_and_water_rows": int(frame.duplicated([code_field, "water"], keep=False).sum()),
        "duplicate_feature_uuid_count": int(frame.pdok_feature_id.duplicated().sum()),
        "water_counts": {str(k): int(v) for k, v in frame.water.value_counts(dropna=False).items()},
        "years": [int(n) for n in sorted(frame.jaar.dropna().unique())], "crs": str(frame.crs),
        "bounds_rd": frame.total_bounds.tolist(), "geometry_types": frame.geom_type.value_counts().to_dict(),
        "null_geometry_count": int(frame.geometry.isna().sum()), "empty_geometry_count": int(frame.geometry.is_empty.sum()),
        "invalid_geometry_count": int((~frame.geometry.is_valid).sum()),
        "invalid_geometries": [{"feature_id": row.pdok_feature_id, "code": row[code_field], "reason": explain_validity(row.geometry)}
                               for _, row in frame.loc[~frame.geometry.is_valid].iterrows()],
        "pages": page_info, "pagination_exhausted": True,
        "server_number_matched": next(iter(matched_counts)) if matched_counts else None,
        "schema_fields_missing": schema_missing, "unexpected_properties_retained": sorted(set(original_fields) - expected_fields),
    }
    return frame, check


def write_fields(frame, collection, schema, aliases):
    result = []
    for field in frame.columns:
        group, unit, reference = field_context(field)
        series = frame[field]
        base = {"collection": collection, "field": field, "original_api_property": field not in {"geometry", "pdok_feature_id"},
                "schema_type": schema.get("properties", {}).get(field, {}).get("type", "geometry" if field == "geometry" else "string"),
                "saved_dtype": str(series.dtype), "description_zh": FIELD_ZH.get(field, "未核实；已保留原字段"),
                "alias_nl_from_cbs": aliases.get(field, {}).get("alias_nl", ""),
                "cbs_2025_availability_symbol": aliases.get(field, {}).get("availability_2025", ""),
                "category": group, "unit": unit, "reference_date_or_year": reference,
                "row_count": len(frame), "null_count": int(series.isna().sum()), "empty_string_count": 0,
                "special_code_counts": "{}", "usable_value_count": 0, "valid_min": "", "valid_max": "", "examples": ""}
        if field != "geometry":
            null_mask = series.isna()
            empty_mask = series.map(lambda value: isinstance(value, str) and not value.strip())
            special_mask = series.map(lambda value: False if pd.isna(value) else is_special(value))
            special_counts = {str(code): int(series.map(lambda value: False if pd.isna(value) else str(value) in {str(code), str(float(code))}).sum()) for code in SPECIAL_CODES}
            base.update({"empty_string_count": int(empty_mask.sum()), "special_code_counts": json.dumps(special_counts),
                         "usable_value_count": int((~null_mask & ~empty_mask & ~special_mask).sum()),
                         "examples": json.dumps([str(x) for x in series.dropna().unique()[:4]], ensure_ascii=False)})
            if pd.api.types.is_numeric_dtype(series):
                valid = series[~null_mask & ~special_mask]
                if len(valid):
                    base.update({"valid_min": float(valid.min()), "valid_max": float(valid.max())})
        result.append(base)
    return result


def validate_hierarchy(frames):
    gm, wk, bu = [frames[name] for name in COLLECTIONS]
    wijk_codes = set(wk.wijkcode)
    checks = {
        "buurten_with_unknown_wijk": sorted(set(bu.wijkcode) - wijk_codes),
        "wijken_without_buurten": sorted(wijk_codes - set(bu.wijkcode)),
        "buurtcode_wijkcode_mismatch": bu.loc[bu.apply(lambda r: "WK" + r.buurtcode[2:8] != r.wijkcode, axis=1), "buurtcode"].tolist(),
        "all_municipality_codes_GM0363": all(frame.gemeentecode.eq(MUNICIPALITY).all() for frame in frames.values()),
    }
    if all(frame.geometry.is_valid.all() and not frame.geometry.isna().any() for frame in frames.values()):
        municipal = gm.geometry.union_all()
        for name in ("wijken", "buurten"):
            combined = frames[name].geometry.union_all()
            checks[name + "_union_vs_gemeente"] = {
                "gemeente_union_area_m2": float(municipal.area), "layer_union_area_m2": float(combined.area),
                "missing_from_layer_m2": float(municipal.difference(combined).area),
                "outside_gemeente_m2": float(combined.difference(municipal).area),
                "symmetric_difference_m2": float(municipal.symmetric_difference(combined).area),
            }
    return checks


def acquisition_report(out, provenance, checks, hierarchy, inventory):
    lines = ["CBS Wijken en Buurten 2025：Amsterdam 数据获取报告", "",
             "获取时间 UTC：" + provenance["retrieved_utc"], "API：" + BASE_URL,
             "仅获取 Amsterdam（GM0363），没有下载全国矢量数据或无关城市记录。", "",
             "一、获取方法", "实际 collections：gemeenten、wijken、buurten。",
             "每个要素请求及后续分页均包含 gemeentecode=GM0363，并要求 EPSG:28992。",
             "未指定属性子集；保留返回的全部属性、几何、水域记录与特殊值。",
             "按官方 rel=next 链接读到终页，并检查每条记录的市代码、年份和 UUID。",
             "接口未提供 numberMatched 时，只能确认分页穷尽；不能宣称有独立服务器总数核对。", "",
             "二、文件、图层与记录数"]
    for name, check in checks.items():
        lines += [f"{name}: {check['rows']} 条；{check['unique_regional_codes']} 个唯一行政代码；water={check['water_counts']}。",
                  f"文件：{out / ('amsterdam_' + name + '_2025.gpkg')}；图层：{name}",
                  f"原始 API 属性 {check['original_attribute_count']} 个，另保留 pdok_feature_id 和 geometry。",
                  f"CRS={check['crs']}；bounds={check['bounds_rd']}；空几何={check['null_geometry_count']}；空对象={check['empty_geometry_count']}；无效几何={check['invalid_geometry_count']}。",
                  f"原始几何、全部属性与 GeoPackage 回读逐项比较：{check.get('roundtrip_exact', False)}。"]
    lines += ["", "三、完整性与层级", json.dumps(hierarchy, ensure_ascii=False, indent=2),
              "要素数不等于行政单元数：相同代码可因水陆分开而出现多条记录；不据此去重。",
              "空间差异单位为平方米，属于边界质量核对；微小差异不等同于漏下载。", "",
              "四、缺失值与统计属性",
              "原始 null、空字符串和 -99997/-99995/-99991 均分别统计；文件中不替换、不填补。",
              "API 实测以负值返回特殊码；CBS 说明页面以 99997/99995/99991 列示其语义，保留原始符号。",
              "-99997=保密或没有数据；-99995=后续版本公布；-99991=不再在该空间层级公布。",
              "它们不能作为真实人口、比例或面积参与后续运算。",
              "人口、年龄比例、家庭数量与家庭结构等现有字段已完整保留。",
              "当前 API schema/实际响应没有收入、住房存量、房价、产权等字段；没有删除这些字段，也没有另行补数。",
              "私人家庭数量 aantal_huishoudens 不等于住房数量。",
              "字段清单 field_inventory.csv 覆盖各层全部保存字段，列明类型、中文含义、单位、参考时间、null 和特殊码数量。",
              "逐字段缺失值结果亦见 validation_report.json；水域记录的统计缺失应单独识别。"]
    for name, check in checks.items():
        fields = check["field_quality"]
        nulls = sum(field["null_count"] for field in fields)
        special_totals = {str(code): sum(json.loads(field["special_code_counts"]).get(str(code), 0) for field in fields) for code in SPECIAL_CODES}
        lines.append(f"{name}：所有字段合计 null 单元格={nulls}；特殊码单元格={special_totals}。")
        for key in ("aantal_inwoners", "percentage_personen_65_jaar_en_ouder", "aantal_huishoudens", "gemiddelde_huishoudsgrootte"):
            quality = next(field for field in fields if field["field"] == key)
            lines.append(f"  {key}：null={quality['null_count']}，特殊码={quality['special_code_counts']}，可用值={quality['usable_value_count']}/{quality['row_count']}。")
    lines += ["", "五、年份与来源限制",
              "所有记录 jaar=2025；区划代码 jrstatcode 含 2025 前缀。",
              "人口、性别、年龄、婚姻、来源和私人家庭指标：根据 CBS 定义，为该年 1 月 1 日，即 2025-01-01。",
              "地址相关指标依据该年 1 月 1 日；面积是 2025 区划对应面积，水陆划分底图依 API 为 Bodemgebruik 2017。",
              "PDOK collection 更新时间为 " + str(provenance["collection_updated"]),
              "更新时间不是统计参考年份；收入、住房字段未返回，因此本次没有可报告的这些指标年份。",
              "CBS 官方说明：Wijk/Buurt 人口等计数随机舍入至 5 的倍数，汇总可能与市级不完全相等。",
              "官方说明为多年份通用文档，不能据其列出的全部变量认定本 API 都已提供。", "",
              "六、后续读取与使用",
              "GeoPackage 均为 EPSG:28992，与现有 LIWO 洪水栅格一致。",
              "后续可用 geopandas.read_file(path, layer='gemeenten'/'wijken'/'buurten') 读取。",
              "water='JA' 与 water='NEE' 均已保留；研究区域选择应显式决定是否包含水域。",
              "不要将 wijkcode/buurtcode 转为数字，也不要仅按 jrstatcode 静默删除水陆记录。",
              "本次不裁剪洪水、不计算暴露、不创建 Notebook、不开展风险或优先级分析。", "",
              "七、原始文件保护", "现有 TIFF 和日志的 SHA-256 前后比较结果：" + str(provenance["existing_files_unchanged"]), "",
              "八、来源与授权", "提供方：CBS；几何来源包括 CBS 与 Kadaster；PDOK API 许可 CC BY 4.0。",
              *[key + ": " + value for key, value in DOC_URLS.items()], "",
              "完整获取代码：fetch_cbs_2025_amsterdam.py；依赖版本：requirements-cbs.txt。",
              "raw/ 保存只含 Amsterdam 的逐页原始 JSON；metadata/ 保存 API schema、queryables 和官方说明网页。",
              "已有 GeoPackage 不会被脚本覆盖；再次运行请用 --output-dir 指定新的输出目录。"]
    (out / "CBS_2025_Amsterdam_数据获取报告.txt").write_text("\n".join(lines) + "\n", encoding="utf-8-sig")


def acquire_cbs(output_dir=DEFAULT_OUTPUT, page_size=100):
    """Fetch, preserve, validate and save the three Amsterdam collections."""
    out = Path(output_dir).expanduser().resolve()
    if not 1 <= page_size <= 1000:
        raise ValueError("PDOK limit must be between 1 and 1000")
    for name in COLLECTIONS:
        if (out / f"amsterdam_{name}_2025.gpkg").exists():
            raise FileExistsError("Refusing to overwrite an existing GeoPackage; choose a new --output-dir")
    out.mkdir(parents=True, exist_ok=True)
    for folder in ("raw", "metadata"):
        (out / folder).mkdir(exist_ok=True)
    # Read-only hashes include all existing project files outside the output tree.
    project_root = out.parent.parent if out.name == "cbs" and out.parent.name == "data" else None
    protected = {}
    if project_root:
        for path in project_root.rglob("*"):
            if path.is_file() and not path.is_relative_to(out):
                with path.open("rb") as stream:
                    protected[str(path)] = hashlib.file_digest(stream, "sha256").hexdigest()
    client, frames, checks, inventory = Client(out), {}, {}, []
    try:
        landing = client.get(BASE_URL, {"f": "json"}).json()
        collections = client.get(BASE_URL + "/collections", {"f": "json"}).json()
        api = client.get(BASE_URL + "/api", {"f": "json"}).json()
        save_json(out / "metadata" / "landing.json", landing)
        save_json(out / "metadata" / "collections.json", collections)
        save_json(out / "metadata" / "openapi.json", api)
        collection_meta = {item["id"]: item for item in collections["collections"]}
        if not set(COLLECTIONS).issubset(collection_meta):
            raise RuntimeError("One or more required collections are unavailable")
        aliases, documentation_status = {}, {}
        for name, url in DOC_URLS.items():
            try:
                response = client.get(url)
                (out / "metadata" / (name + ".html")).write_bytes(response.content)
                documentation_status[name] = {"url": response.url, "archived": True}
                if name == "cbs_variable_availability":
                    parser = AppendixParser()
                    parser.feed(response.text)
                    for row in parser.rows:
                        if len(row) >= 7 and row[0].isdigit():
                            aliases[row[1]] = {"alias_nl": row[2], "availability_2025": row[6]}
            except requests.RequestException as exc:
                documentation_status[name] = {"url": url, "archived": False, "error": str(exc)}
        save_json(out / "metadata" / "cbs_variable_aliases.json", aliases)
        for name in COLLECTIONS:
            schema = client.get(f"{BASE_URL}/collections/{name}/schema", {"f": "json"}).json()
            queryables = client.get(f"{BASE_URL}/collections/{name}/queryables", {"f": "json"}).json()
            save_json(out / "metadata" / (name + "_schema.json"), schema)
            save_json(out / "metadata" / (name + "_queryables.json"), queryables)
            if "gemeentecode" not in queryables.get("properties", {}):
                raise RuntimeError("gemeentecode is not a documented filter")
            frame, check = acquire_collection(client, name, page_size, schema)
            gpkg_path = out / f"amsterdam_{name}_2025.gpkg"
            frame.to_file(gpkg_path, layer=name, driver="GPKG", engine="pyogrio", index=False)
            readback = gpd.read_file(gpkg_path, layer=name, engine="pyogrio")
            if len(readback) != len(frame) or readback.crs != frame.crs:
                raise RuntimeError("GeoPackage row count or CRS changed")
            pd.testing.assert_frame_equal(frame.drop(columns="geometry"), readback[frame.columns].drop(columns="geometry"), check_dtype=False, check_exact=True)
            if not all(a.equals_exact(b, 0) for a, b in zip(frame.geometry, readback.geometry)):
                raise RuntimeError("GeoPackage geometry coordinates changed")
            check["roundtrip_exact"] = True
            check["gpkg_bytes"] = gpkg_path.stat().st_size
            check["gpkg_layers"] = pyogrio.list_layers(gpkg_path).tolist()
            fields = write_fields(frame, name, schema, aliases)
            check["field_quality"] = fields
            frames[name], checks[name] = frame, check
            inventory.extend(fields)
        hierarchy = validate_hierarchy(frames)
        unchanged = True
        for path, expected_hash in protected.items():
            with Path(path).open("rb") as stream:
                actual_hash = hashlib.file_digest(stream, "sha256").hexdigest()
            unchanged &= actual_hash == expected_hash
        provenance = {"api": BASE_URL, "municipality": MUNICIPALITY, "dataset_year": 2025, "crs": "EPSG:28992",
                      "retrieved_utc": utc_now(), "collection_updated": {name: collection_meta[name].get("updated") for name in COLLECTIONS},
                      "provider": "CBS", "geometry_attribution": "CBS and Kadaster", "license": "CC BY 4.0",
                      "all_original_properties_retained": True, "water_records_retained": True, "special_values_retained": True,
                      "geometry_repaired_or_simplified": False, "other_city_feature_requests": 0,
                      "documentation": documentation_status, "existing_file_hashes": protected, "existing_files_unchanged": unchanged,
                      "package_versions": {"python": platform.python_version(), "requests": requests.__version__, "geopandas": gpd.__version__,
                                           "pandas": pd.__version__, "pyogrio": pyogrio.__version__, "shapely": shapely.__version__, "pyproj": pyproj.__version__}}
        save_json(out / "provenance.json", provenance)
        save_json(out / "validation_report.json", {"collections": checks, "hierarchy": hierarchy})
        with (out / "field_inventory.csv").open("w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(inventory[0]))
            writer.writeheader()
            writer.writerows(inventory)
        (out / "requirements-cbs.txt").write_text("\n".join(f"{name}=={version}" for name, version in provenance["package_versions"].items() if name != "python") + "\n", encoding="utf-8")
        acquisition_report(out, provenance, checks, hierarchy, inventory)
        if not unchanged:
            raise RuntimeError("An existing project file changed during acquisition")
        print(json.dumps({"output_dir": str(out), "collections": {name: {key: value for key, value in check.items() if key not in {"field_quality", "original_attributes", "pages"}} for name, check in checks.items()}, "hierarchy": hierarchy, "existing_files_unchanged": unchanged}, ensure_ascii=False, indent=2), flush=True)
        return {"output_dir": out, "frames": frames, "validation": checks, "hierarchy": hierarchy}
    finally:
        save_json(out / "request_log.json", client.log)
        client.session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--page-size", type=int, default=100)
    args = parser.parse_args()
    acquire_cbs(args.output_dir, args.page_size)
