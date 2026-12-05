"""Create the Chinese validation report and field dictionary from saved QA.
Only writes inside data/fcab. Does not run any notebook or exposure model.
"""
from pathlib import Path
import json,datetime,csv,sys
import pandas as pd
from download_fcab import digest,save_json,SOURCES,API_SOURCES

sys.stdout.reconfigure(encoding="utf-8")
P=Path(__file__).resolve().parent
R=P.parents[1]

def main():
    s=json.loads((P/"validation_summary.json").read_text(encoding="utf-8"))
    prov=json.loads((P/"provenance.json").read_text(encoding="utf-8"))
    prov.update({"documentation_urls":SOURCES,"metadata_api_urls":API_SOURCES,
        "official_national_download":"https://api.cas-platform.com/download-api/download?datasets=wateroverlast/waterdiepte_hevige_neerslag/waterdiepte_70mm_1h/fcab_omgevingsscore_wateroverlast",
        "national_archive_not_downloaded":True,"raw_data_preserved":"raw/wfs_pages/*.geojson: exact original bbox response bodies, not screenshot-derived data",
        "official_archive_object_last_modified":"2026-09-03T10:02:19.413000+00:00",
        "updated_method_figure":"sources/0c740e84-a48f-4684-aaf1-0b4a6c4eef76.jpeg",
        "technical_document":{"document_date":"2026-09-04","pdf_creation":"2026-10-02","physical_pages":27},
        "additional_official_references":{"map_story":"https://www.klimaateffectatlas.nl/nl/waterdiepte-bij-korte-extreme-regen","DGBC_method_package":"https://www.dgbc.nl/publicaties/framework-climate-adaptive-buildings/"},
        "nodata_semantics_status":"Partially documented, not fully resolved: -9999 encoding verified; BGT water masks explicit; building DEM treatment explicit; dry/negative-depth/FCAB percentile NoData rules not fully documented.",
        "source_access_limitations":["DutchClimateRisk HTML read via web research, but Python requests archive attempts encountered redirect loops; errors saved separately.","DGBC lists an 8 September 2026 explanatory attachment behind login/guest contact form; no personal information submitted, attachment not acquired.","Native FCAB source does not expose input pixel count, missing pixel count, full raw depth series, BAG snapshot date, or percentile implementation."],
        "unknown_policy":"Official Onbekend overrides any numeric waterdiepte_p99. Missing matches and zero-VBO non-coverage stay separate; no missing value is imputed as zero.",
        "buurt_assignment":"Maximum positive footprint overlap with 517 non-water buurten; lexicographic code breaks exact ties. Native source geometry ownership is a QA table. Existing-building comparisons reuse verified current BAG unique ownership, as in the previous test.",
        "validation_results":"validation_summary.json","field_dictionary":"field_dictionary.csv","report":"validation_report.txt",
        "raw_raster_source_identity":"metadata/raw_raster_source_identity.json: all 20 current object ETags matched local single-part or 5MiB-part multipart MD5 ETags, and byte counts matched.",
        "software":s["software"]})
    save_json(P/"provenance.json",prov)
    fields=[
        ("identificatie_bag","string","","BAG Pand ID；原样保存16位字符串，保留前导零","FCAB原生","0%缺失；139068唯一ID；禁止仅筛0363前缀，会漏Weesp等ID"),
        ("geometry / geom","Polygon","EPSG:28992, metre","官方完整建筑轮廓","FCAB原生","只按市域正面积相交选择；不裁切建筑"),
        ("bouwjaar","integer","year","FCAB使用的建筑建造年份","FCAB原生","与当前BAG bag_bouwjaar分开保存；不能推断FCAB的BAG快照时间"),
        ("ahn_invliegjaar","number","year","地形航测年份，不是AHN版本号","FCAB原生","本市139068条均为2023；0%缺失"),
        ("waterdiepte_p99","number","m above ground","官方发布的建筑及0.5m周边水深P99摘要；不是全部原始像元","FCAB原生","116条NULL(0.0834%)；Onbekend即使本字段非空仍未知；不能据此填补原始TIFF NoData"),
        ("waterdiepte_klasse","string","category","官方暴露等级，保留荷兰语原标签","FCAB原生","0–2、2–10、10–15、15–20、20–30、meer dan 30 cm及Onbekend；不得把Onbekend当0"),
        ("wfs_feature_id","string","","原始WFS要素ID","WFS信封属性","不是BAG ID；分页重复检查辅助键"),
        ("score_valid","boolean","","类别已知且P99非空、非负","QA派生，CSV中","与原始类别并存；未知类别优先"),
        ("score_state","string","","valid_score / published_unknown / missing_or_invalid_attributes","QA派生，CSV中","本批135948有效、3120官方未知"),
        ("score_high_or_very_high","boolean","","有效且属于20 tot 30 cm或meer dan 30 cm","QA派生，CSV中","用于8社区方法比较，不是综合指数；保留源类别，不重新推导边界"),
        ("fcab_owner_buurtcode","string","CBS 2025 Buurt","官方FCAB完整几何与517陆地Buurt最大正面积相交唯一归属","QA派生，CSV中","并列取代码升序首条；203条全部位于水体Buurt，未强制就近分配"),
        ("identificatie / bag_bouwjaar / status / aantal_verblijfsobjecten / gebruiksdoel","mixed","","来自现有BAG的关联属性；用途保持多值","BAG补充，仅匹配表","不是FCAB原生字段；按用途展开统计不具可加性"),
        ("coverage_state","string","","有效、官方未知、字段异常、当前零VBO未匹配、当前有VBO未匹配","QA派生，匹配表","未匹配原因只作可验证资格分类，不把数据时间差推测当事实"),
        ("owner_buurtcode","string","CBS 2025 Buurt","当前现有建筑在前次测试中确定的唯一归属","复用已验证归属表","当前BAG与FCAB本地几何可能有版本差异；未更改原建筑几何"),
    ]
    with (P/"field_dictionary.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["field","storage_type","unit","definition","origin","interpretation_and_missing_rule"]);w.writerows(fields)
    comparison=pd.read_csv(P/"eight_buurt_comparison.csv")
    rows="\n".join(f"{x.buurtnaam} | N={x.total_buildings} | FCAB有效={x.fcab_valid} | 先前确认暴露/共同有效分母={x.previous_confirmed_pct_common_valid:.2f}% | FCAB高+很高/共同有效分母={x.fcab_high_pct_among_valid:.2f}% | FCAB未知={x.fcab_published_unknown} | 未匹配={x.fcab_not_matched}" for x in comparison.itertuples())
    classes="\n".join(f"{k}: {v:,}" for k,v in s["class_counts"].items())
    report=f"""Amsterdam FCAB 2026 建筑暴露数据获取与验证报告
核查日期：2026-11-30（America/New_York）；实际UTC请求时间见各原始响应、provenance.json与request_log.json。
所有数量均为本次实际下载与现有项目文件的已验证结果；官方说明、未核实事项及推测分别标注。

1. 结论与适用范围
【判断】可将2026 FCAB官方分类作为“含至少一个使用单元的现有建筑”的社区暴露分析主要数据来源，条件是保留未知、未匹配、覆盖率与时间差，不把结果解释成损失概率或适应性改造优先级。
【限制】它不覆盖所有197045栋现有建筑；59312栋当前零VBO建筑全部未匹配。若坚持以全部现有建筑为研究对象，FCAB不能单独替代完整的Building Exposure Analysis，只能作为主要覆盖子集及方法比较参照。
【判断】不构成独立验证基准：FCAB与自定义测试共用70mm/1h模型。它提供官方派生分类，但没有解决原始水深TIFF所有NoData像元的含义。

2. 来源、版本、许可及获取方式
【官方】评分所有者Climate Adaptation Services，托管Klimaateffectatlas；水深模型由Nelen & Schuurmans制作，使用Rana。70mm/1h情景，不是观测灾损。
官方介绍：https://dutchclimaterisk.nl/hazards-data/water-related/acute/flood-pluvial-0/data-access/
官方地图故事：https://www.klimaateffectatlas.nl/nl/waterdiepte-bij-korte-extreme-regen
官方数据门户：https://kea-downloadportal.cas-platform.nl/
【已验证】WFS2.0.0与WMS可用，图层kea_public:nl_fcab_omgevingsscore_wateroverlast_v20260806。版本后缀为20260806，不能据此断言每条记录采集于8月6日。
WFS：https://cas.cloud.sogelink.com/public/data/org/gws/YWFMLMWERURF/kea_public/wfs
【已验证】官方download-api列出全国ZIP 812819123字节，ZIP内GPKG解压大小2223136768字节及SLD；对象存储最后更新时间2026-09-03T10:02:19Z。SLD对象于9月15日更新。对象更新时间不是BAG或模型输入日期。
【官方】下载门户标明CC BY4.0，署名“Klimaateffectatlas, 2026”。证据sources/portal_app.js，许可原文已存档。
【已验证】采用WFS空间查询，而非全国ZIP或从颜色识别。bbox来自CBS GM0363水陆两条市界的并集；198414候选分40页下载，每页请求5000条，按BAG ID稳定排序并跟随next链接。前后hits均198414，返回总数、唯一BAG ID、唯一要素ID、排序连续性均通过；无重复或失败页。活服务无事务快照保障，前后相同计数不能数学上排除同时编辑。
【已验证】以完整轮廓与市界的正面积相交精筛，保留139068条；不按城市名、邮编或ID前缀筛选，不裁切边界建筑。Weesp包含在内。bbox候选原始GeoJSON响应原样保留，市外候选不进入最终GPKG。

3. 保存成果
工作目录：{P}
amsterdam_fcab.gpkg：fcab图层，139068条，EPSG:28992；原始5属性、源完整几何与WFS feature ID，无删除未知状态。
raw/wfs_pages/：40份完整原始响应；metadata/request_log.json包含请求URL、起始索引、计数、响应时间及SHA256。
download_fcab.py：可续传下载及来源抓取；validate_fcab.py：质量与匹配检查；finalize_fcab.py：字段字典及本报告生成。
field_dictionary.csv、provenance.json、validation_summary.json、metadata/file_inventory_sha256.json：字段、来源、验证数值与文件校验。
bag_fcab_match.csv.gz、bag_match_by_status.csv：全BAG匹配与资格分层，不删除任何状态。
fcab_attributes_and_buurt.csv.gz、buurt_fcab_class_counts.csv、buurt_current_building_coverage.csv：质量核查归属/分类/覆盖表，不是正式优先级结果。
eight_buurt_comparison.csv、eight_buurt_building_comparison.csv.gz、eight_buurt_state_crosstab.csv：此前8社区逐建筑、社区对照。
published_unknown_records.csv、geometry_version_flags.csv、class_distribution.csv、field_missingness.csv：异常与分布审计。
figures/fcab_coverage.png、figures/eight_buurt_comparison.png：覆盖与方法比较图；已完成图像目视检查。
sources/：原始官方技术PDF、模型元数据ZIP及解包GPKG、官方故事JSON、原始评分流程图、WFS定义与SLD等。
metadata/raster_metadata.json：现有处理后栅格与20原始TIFF完整可读取头信息、标签、范围、分辨率、NoData等。
metadata/raw_raster_source_identity.json：本地原始栅格与当前官方对象的大小、ETag及本地校验记录。

4. 评分方法与等级
【官方】2026修改版采用0.5m周边及P99，排除最高1%极端值；不再等同原始FCAB旧方法。官网文本称直接周边0.5m；官方流程图明确写“pand + buffer”内所有水深像元，即建筑轮廓加缓冲区。不能把它表述成已证明仅使用外侧环，也没有证明排除邻栋轮廓的做法与我们相同。
证据：sources/official_story.json，节点n-uHIRzG、n-CXA6xD；sources/0c740e84-a48f-4684-aaf1-0b4a6c4eef76.jpeg，第2–4步。
【官方】只有至少一个VBO的BAG Pand评分；建造年晚于AHN航测年为未知。
【已验证】本市ahn_invliegjaar全部2023。官方未知3120条中2291建造年较晚、750同年、79较早；所有135948条有效评分均早于2023。这意味着实际数据的同年处理比官网“晚于”措辞更保守，不自行纠正；79条较早建筑的P99全部为空，原因未公开。
【已验证】waterdiepte_p99单位m，源有效类别实际值范围0–0.019、约0.020–0.099、约0.100–0.149、约0.150–0.199、约0.200–0.299、约0.300–6.711。保留源类别，浮点临界值/插值方法未完全公开，不自行重分类。
荷兰语类别 → 官方等级：0 tot 2 cm→无妨碍性水深；2 tot 10 cm→很低；10 tot 15 cm→低；15 tot 20 cm→中；20 tot 30 cm→高；meer dan 30 cm→很高；Onbekend→未知。
来源属性分布（全部市内原始FCAB记录，含当前非现有状态，不能直接当现有建筑统计）：
{classes}
【已验证】P99为NULL有116条(0.0834%)，全部属于Onbekend。未知中3004条P99非空、1869条P99大于零，最高4.040m；必须以未知类别覆盖数值。0–2cm类别71991条为有效官方低暴露，其中61128条P99=0、10863条0<P99<0.02；不是缺测编码。
【限制】原生无用途、状态、VBO数量、原始像元序列、min/mean/max、有效样本数或NoData比例；用途与状态只能从BAG补充。多用途保留多值，用途分组计数可重叠。

5. BAG匹配与空间质量
【已验证】139068条ID全部为16位字符串、唯一；全部匹配本地211539条BAG，无FCAB多余ID。全BAG匹配率65.7411%，原因主要是评分资格不同，不能解读为市域漏下载34%。
现有建筑197045：匹配137620(69.8419%)，有效135746、官方未知1874；未匹配59425=零VBO59312+有VBO113。
现有且有VBO137733：匹配137620(99.9180%)；有效135746，官方未知1874，未匹配113。113条含古老及新建建筑，不能把它们全部归因为新建或时间差。已确认这113条也不在198414条原始bbox候选中；进一步全国ID属性补查60秒超时，不能据此断言全国服务中绝对不存在，具体原因未证实。
【已验证】源FCAB还有1448条在当前BAG不属此前现有状态（含772许可、576开工、90已拆除、7未建成、3误登记）；原样保留，后续按现有状态筛选。
【推测】FCAB与当前BAG快照差异可解释部分113条未匹配和已拆除记录，但源BAG快照日期未提供，无法逐条证实。
【已验证】CRS EPSG:28992；139068个Polygon，空/NULL/无效几何均0；面积1.867–90618.466m²，中位66.938m²；无<1m²或>100000m²。阈值只是异常筛查，不证明每个轮廓语义正确。
范围：[110381.092,476804.095,135438.481,493756.595]。全部位于现有水深栅格总范围内，CRS相同，可空间叠加；矢量没有像元网格，无需把建筑顶点吸附到0.5m网格。
【已验证】138471条与当前BAG拓扑相等；420条交并比<0.9，其中2条零相交，均为2026年建筑且官方未知。保留源几何，不静默替换；详细ID见geometry_version_flags.csv。
【已验证】Weesp现有建筑13468，FCAB匹配7876；有VBO7877中有效6899、未知977、未匹配1。未知占符合资格Weesp建筑约12.40%，明显不能忽略。零VBO5591不参与FCAB。
【已验证】按最大正面积相交、并列Buurtcode升序规则唯一归属，138865条FCAB可归属517陆地Buurt中的514个；81条跨多个Buurt仍只计一次。余203条完整落在CBS水体类Buurt，不强制移入最近陆地社区，其中48条是当前现有建筑。
3个无FCAB社区：Buiteneiland、Pampusbuurt-Oost在现有BAG现有建筑分母中也是0；Nieuwendammerdijk-Zuid只有1栋零VBO现有建筑。未发现这3处存在符合资格建筑的系统性漏下。
【已验证】当前BAG与FCAB各自可归属陆地的匹配建筑，社区归属差异为0。517陆地社区当前现有建筑196989，其中有VBO137685：有效135709、官方未知1863、未匹配113；另59304零VBO无FCAB。

6. 与此前8个测试社区比较
【已验证】复用已有保存的统计，不重新运行Notebook或水深模型。此前定义：外侧2m、排除邻栋、>=20cm积水至少1m²；缺测采用保守上下界，不填零。8社区3063栋，其中447确认暴露、2612未知、4确认未暴露。
FCAB匹配2200，有效2190、官方未知10；未匹配863=零VBO861+有VBO2。此前2612未知中，1817有FCAB有效评分，其中1113为0–2cm、482为2–10cm、146为10–15cm、55为15–20cm、21为高/很高；其余795仍缺乏有效FCAB评分。
下面两种比例使用同一组FCAB有效匹配建筑为分母；此前未知仍保留，不把其余建筑当作未暴露。前一比例是“已确认暴露下界”，后一比例是官方已知类别比例，概念不完全相同：
{rows}
【已验证】共同有效子集的8社区排序Spearman=1.000；若使用原来全部样本下界排序与FCAB有效分母排序比较，为0.9524。不同分母不能混称同指标。
【限制】372栋此前确认暴露且FCAB有效的建筑中，294属FCAB高/很高、78属更低类；另21栋此前未知却是FCAB高/很高。0.5m/P99与2m/面积阈值不是同一定义，这不是简单对错判定，也不能用此证明NoData=0。共享模型、8社区小样本且非随机选择，排序一致不代表全市或真实灾损验证通过。

7. 原始70mm/1h水深完整元数据及NoData核查
【已验证】20原始TIFF：EPSG:28992、Float32、0.5m、NoData=-9999、scale=1、offset=0，无内嵌单位及完整NoData原因字段。已存每个文件完整头信息和标签。当前官方对象的20个大小全部一致；1个普通MD5 ETag及19个5MiB分块MD5 ETag全部与本地计算一致，支持本地原始文件与现行对象一致，而不只是文件名相同。
【已验证】处理后amsterdam栅格60000×40000，范围[110000,475000,140000,495000]，同CRS/0.5m。Notebook第32单元格合并时设置-9999；第37单元格又把517陆地社区范围外设为-9999。因此处理后同一编码同时包含源NoData及研究区外掩膜，不可一概赋零。
【官方】技术PDF实体第19页(印刷p17，§4.1)：输出为地面以上最大水深(m)，0.5m；计算网格10或20m，水位空间插值后减DEM，再按模型分区截取、合并、切为5km块。0.5m输出不等于水动力求解网格0.5m。
【官方】实体第9页(印刷p7，§2.7.2)：建筑DEM设为估计楼面+10m，主要用3DBAG LoD1.2，部分回退普通BAG；屋顶单元的插值伪影另作处理。实体第19–20页(§4.1.1)说明屋顶全占单元的最大水位用邻单元平均修正。文档没有说所有建筑轮廓统一输出-9999，不能把空间相关当成一一对应掩膜。
【官方】实体第20页(印刷p18，§4.1.2)：BGT水域水深设为NoData，因为水底高程未知。水域邻近仍可能有有效水深。
【官方】官网“无水或<2cm不显示”描述的是展示。已验证原始/测试统计存在有效零值及0–2cm水深，FCAB也单列有效0–2cm；不能把展示阈值当成TIFF缺测编码规则。
【尚未核实】干燥、负计算水深、楼体像元、掩膜边缘与模型空缺是否都使用-9999及其相互区别；FCAB求P99时如何处理-9999/无有效像元、是否补零、像元选取与面积权重、邻栋排除方式，未获得完整可复现规则。API仅提供结果，不提供上述过程参数。明确的数值编码与部分掩膜规则已经确认，但“所有NoData的真实语义”仍未解决。
【已验证】官方模型元数据ZIP完整取得；市域正面积相交39分区，ahn5_percentage均100%，原始peildatum_brondata为30区2023-07-01、9区2021-07-01（有些ahn_versie字段同时写4+5+6，保留原值）。该日期字段不能擅自解释成FCAB的BAG快照日。FCAB航测年2023、CBS2025、BAG2026-11-30与2026制图年存在时间差；制图年不代表2026地形或全部建筑被模拟。
【访问限制】DGBC官网说明存在2026-09-08方法变更附件，但要求登录或填写姓名邮箱下载，本次未提交信息，附件未获取。两个DutchClimateRisk网页已通过网页检索读取，但Python原样归档遇重定向循环；sources错误日志保留。技术PDF、故事JSON、方法流程图、服务schema/SLD、官方API元数据均已取得。

8. 对已有Hazard Analysis的影响与后续优先级
【代码证据】组员Notebook第52单元格均值/中位数显式排除-9999；它们目前只能解释为“有效水深像元条件下”的统计。第78单元格阈值积水面积除完整Buurt几何面积，第79单元格则除有效像元面积，两个分母应严格区分；CBS非水体类Buurt几何内部仍可含水面。
【代码证据】第139、144单元格把中位水深与>=10/30cm面积比例组成既有Hazard Index。当前NoData含义未完全解决，均值/中位数与覆盖率、阈值比例分母、由此产生的既有排名都需重新审查解释；不能仅改成零重算，也不声称原结果全部错误。这里仅记录现有代码，没有构建或修改指数，Notebook单元格有无保存输出详见metadata/hazard_notebook_relevant_cells.json。
优先级1：向数据维护方取得源TIFF每类-9999规则、FCAB P99的NoData/空窗口/同年建筑判定说明及源BAG快照日期；本次未联系外部机构。
优先级2：若采用FCAB为主要暴露来源，把研究对象明确为此前现有状态且VBO>=1，并按当前BAG唯一归属517陆地社区；官方Onbekend和113条未匹配独立保留；48条水体社区记录独立报告。不能将59312零VBO建筑假设安全。
优先级3：社区同时报告总现有建筑数、符合资格数、有效评分数、官方未知数、未匹配数、六类分布与评分覆盖率。可报告“高/很高÷有效评分数”，必须标为有效评分子集比例，并同时报告以符合资格数为分母的暴露下界/上界。无有效评分或无符合资格建筑的社区应为NA/不适用，不能填0。Weesp及新建社区应重点显示未知比例。
优先级4：使用BAG用途补充住宅、工业等分组，多用途不强制单一分类；审查420个几何版本差异及113条有VBO未匹配，再开展正式社区分析。继续把原始水深用于空间机制检查，但在NoData语义明确前不以其填补FCAB未知。
【限制】FCAB只衡量特定降雨情景下建筑环境暴露，不包含地板高度、地下室、门槛、在地防护、人员/资产损失或社会脆弱性，不等于完整洪水风险，更不是适应性改造优先级。不同等级不可擅自当等距数值求均分。情景的1:100示意标签不能直接解释为当前气候的逐建筑年淹水概率。

9. 复现与文件保护
在现有GIS环境依次运行download_fcab.py、validate_fcab.py、finalize_fcab.py；audit_raster_sources.py可复核原始TIFF来源校验。下载默认复用缓存，不自动刷新成混合版本；如需新快照应另用空输出目录并重新验证。--sources-only仅补充文档。验证脚本不运行Notebook、不生成缓冲区、不计算新的暴露模型。
【已验证】metadata/protected_inputs.json列出的BAG、CBS、两个既有Notebook、处理后水深栅格、此前测试CSV共8项SHA256前后相同；20个原始TIFF亦仅只读检查。新成果仅写入data/fcab；未修改原Notebook、原始数据或项目分析框架，未构建综合指数、未将缺测赋零。
"""
    (P/"validation_report.txt").write_text(report,encoding="utf-8")
    files={str(f.relative_to(P)):{"bytes":f.stat().st_size,"sha256":digest(f)} for f in P.rglob("*") if f.is_file() and f.name!="file_inventory_sha256.json"}
    save_json(P/"metadata/file_inventory_sha256.json",files)
    print("Saved Chinese report, field dictionary, updated provenance and",len(files),"file checksums.")

if __name__=="__main__":main()
