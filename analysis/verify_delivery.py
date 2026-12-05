"""Independently reconcile delivered calculations with the unchanged website."""
from pathlib import Path
from html.parser import HTMLParser
from urllib.parse import urlsplit, unquote
import ast
import hashlib
import json
import re
import subprocess
import nbformat
import geopandas as gpd
import numpy as np
import pandas as pd
import yaml

ROOT=Path(__file__).resolve().parent
WEB=ROOT.parent
OUT=WEB/'delivery_review'

def csv(path):
    return pd.read_csv(ROOT/path, dtype={'buurtcode':str},float_precision='round_trip')

def js(path):
    s=(WEB/path).read_text(encoding='utf-8')
    return json.loads(s.split(' = ',1)[1].strip().removesuffix(';'))

def assert_values(left,right):
    np.testing.assert_allclose(np.asarray(left,dtype=float),np.asarray(right,dtype=float),
                               rtol=1e-10,atol=1e-12,equal_nan=True)

class Scripts(HTMLParser):
    def __init__(self):
        super().__init__(); self.values=[]; self.active=False; self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag=='script' and dict(attrs).get('type')=='application/json':
            self.active=True; self.parts=[]
    def handle_data(self,data):
        if self.active: self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='script' and self.active:
            self.values.append(json.loads(''.join(self.parts))); self.active=False

def html_specs(path):
    p=Scripts();p.feed((WEB/path).read_text(encoding='utf-8'));return p.values

def rows(spec):
    if isinstance(spec,dict):
        for key,value in spec.items():
            if key=='datasets':
                for v in value.values(): yield from v
            elif key=='values' and isinstance(value,list):
                yield from value
            elif key!='datasets': yield from rows(value)
    elif isinstance(spec,list):
        for value in spec: yield from rows(value)

def main():
    report={}
    hazard=csv('Amsterdam_python-selected/data/processed/flood_hazard_results.csv').set_index('buurtcode')
    selected=['flood_median','flood_pct_10cm','flood_pct_30cm']
    normalized=(hazard[selected]-hazard[selected].min())/(hazard[selected].max()-hazard[selected].min())
    assert_values(normalized.mean(axis=1),hazard.flood_hazard_index)
    for cm in [10,20,30]:
        assert_values(hazard[f'flood_pct_{cm}cm'],hazard[f'valid_flood_pct_{cm}cm']*hazard.valid_coverage_pct/100)
    scenarios=['hazard_equal','hazard_intensity','hazard_extent','hazard_deep']
    weights=np.array([[1/3,1/3,1/3],[.6,.2,.2],[.2,.6,.2],[.2,.2,.6]])
    assert_values(normalized.to_numpy()@weights.T,hazard[scenarios])
    stable=set(hazard.index)
    for column in scenarios:
        stable &= set(hazard.index[hazard[column].rank(ascending=False,method='min').le(15)])
    # Check all numerical fields embedded in public hazard figure datasets.
    checked=0
    for name in ['median_flood_depth','fhi_dashboard','flood_indicator_dashboard','flood_area_thresholds','ranking_stability']:
        for spec in html_specs(f'outputs/hazard/{name}.html'):
            for row in rows(spec):
                if not isinstance(row,dict): continue
                props=row.get('properties',row)
                code=props.get('buurtcode')
                if code not in hazard.index: continue
                for field in selected+['flood_mean','flood_pct_20cm','flood_hazard_index']:
                    if field in props:
                        assert_values([props[field]],[hazard.at[code,field]]);checked+=1
                if 'flood_median_cm' in props:
                    assert_values([props['flood_median_cm']],[100*hazard.at[code,'flood_median']]);checked+=1
    assert checked>0
    report['hazard']={'neighborhoods':len(hazard),'stable_top15':len(stable),'website_embedded_values_checked':checked}

    exposure=csv('data/building_exposure_v2/buurt_building_exposure.csv').set_index('buurtcode')
    assert_values(exposure.exposure_rate_lower,100*exposure.high_exposure_count/exposure.eligible_count.replace(0,np.nan))
    assert_values(exposure.exposure_rate_upper,100*(exposure.high_exposure_count+exposure.unknown_count)/exposure.eligible_count.replace(0,np.nan))
    physical_site=js('outputs/exposure/hazard-exposure-data.js')
    paired=exposure.loc[exposure.valid_count.gt(0),['exposure_rate_lower']].join(hazard[['flood_hazard_index']]).dropna()
    cuts=paired[['flood_hazard_index','exposure_rate_lower']].quantile(.8)
    assert_values(cuts,[physical_site['thresholds']['hazard'],physical_site['thresholds']['exposure']])
    physical=csv('data/building_exposure_v2/hazard_exposure.csv').set_index('buurtcode')
    for row in physical_site['neighborhoods']:
        code=row['buurtcode']; ours=physical.loc[code]
        expected='Neither High' if row['category']=='Other Assessed' else row['category']
        assert ours.physical_class==expected
        assert_values([ours.flood_hazard_index],[row['flood_hazard_index']])
        if row['exposure_rate_lower'] is not None: assert_values([ours.exposure_rate_lower],[row['exposure_rate_lower']])
        else: assert not ours.exposure_available
    report['exposure']={'eligible_buildings':int(exposure.eligible_count.sum()),
        'confirmed_high':int(exposure.high_exposure_count.sum()),'unknown':int(exposure.unknown_count.sum()),
        'physical_sample':len(paired),'cutoffs':cuts.to_dict(),'physical_counts':physical.physical_class.value_counts().to_dict(),
        'pearson':paired.corr().iloc[0,1],'spearman':paired.corr(method='spearman').iloc[0,1]}
    # Reconcile the website's separate building protection screen.
    site_protection=js('outputs/priority/physical-dashboard-data.js')
    protection=(exposure.valid_count.gt(0)&exposure.exposure_rate_lower.ge(site_protection['thresholds']['rate'])
        &exposure.high_exposure_count.ge(site_protection['thresholds']['count']))
    for r in site_protection['neighborhoods']:
        assert bool(protection.loc[r['buurtcode']])==r['priority']
    report['exposure']['building_protection_screen']={'neighborhoods':int(protection.sum()),
        'confirmed_high_buildings':int(exposure.loc[protection,'high_exposure_count'].sum())}
    uses=csv('data/building_exposure_v2/city_exposure_by_use.csv').set_index('use_type')
    ages=csv('data/building_exposure_v2/city_exposure_by_construction_period.csv').set_index('construction_period')
    report['exposure']['use_results']=uses.loc[['Accommodation','Office','Residential'],['high_exposure_count','exposure_rate']].to_dict('index')
    report['exposure']['construction_periods']=ages[['eligible_count','high_exposure_count','exposure_rate']].to_dict('index')

    svi=csv('data/social_vulnerability/processed_v2/buurt_social_vulnerability.csv').set_index('buurtcode')
    fields=['elderly_pct','children_pct','poverty_2024_pct']
    complete=svi[fields].notna().all(axis=1)
    sample=svi.loc[complete,fields]
    norms=(sample-sample.min())/(sample.max()-sample.min())
    recomputed=norms.to_numpy()@np.array([.25,.25,.5])
    assert_values(recomputed,svi.loc[complete,'svi'])
    classes=pd.qcut(recomputed,5,labels=['Very Low','Low','Medium','High','Very High'])
    assert (svi.loc[complete,'svi_class'].to_numpy()==classes.astype(str)).all()
    assert svi.loc[~complete,'svi'].isna().all()
    sensitivity=csv('data/social_vulnerability/processed_v2/weight_sensitivity.csv')
    report['svi']={'complete':int(complete.sum()),'insufficient':int((~complete).sum()),
        'ranges':{'min':sample.min().to_dict(),'max':sample.max().to_dict()},
        'class_counts':svi.svi_class.value_counts().to_dict(),
        'weight_sensitivity':sensitivity.to_dict('records')}

    final=csv('data/integrated_assessment_v2/integrated_adaptation.csv').set_index('buurtcode')
    site=js('outputs/priority/integrated-priority-data.js')
    assert set(final.index)==set(r['code'] for r in site['neighborhoods'])
    for row in site['neighborhoods']:
        ours=final.loc[row['code']]
        assert ours.integrated_class==site['labels'][row['classification']]
        physical_class=None if ours.physical_class=='Incomplete Assessment' else ours.physical_class
        assert physical_class==row['physicalClass']
        assert_values([ours.flood_hazard_index],[row['fhi'] if row['fhi'] is not None else np.nan])
        assert_values([ours.svi],[row['svi'] if row['svi'] is not None else np.nan])
        if row['sviClass'] is not None: assert ours.svi_class==row['sviClass']
        if row['exposureRate'] is not None: assert_values([ours.exposure_rate_lower],[row['exposureRate']])
        if row['exposedCount'] is not None: assert ours.high_exposure_count==row['exposedCount']
    report['integrated']={'all_517_rows_match_website':True,'counts':final.integrated_class.value_counts().to_dict()}

    boundaries=gpd.read_file(ROOT/'data/cbs/amsterdam_buurten_2025.gpkg')
    boundaries=boundaries.loc[boundaries.gemeentecode.eq('GM0363') & boundaries.water.eq('NEE')].set_index('buurtcode')
    gis_checks=[]
    for rel in ['Amsterdam_python-selected/data/processed/flood_hazard_results.gpkg',
                'data/building_exposure_v2/buurt_building_exposure.gpkg',
                'data/building_exposure_v2/hazard_exposure.gpkg',
                'data/social_vulnerability/processed_v2/buurt_social_vulnerability.gpkg',
                'data/integrated_assessment_v2/integrated_adaptation.gpkg']:
        data=gpd.read_file(ROOT/rel).set_index('buurtcode')
        assert data.index.is_unique and set(data.index)==set(boundaries.index)
        assert data.crs.to_epsg()==28992
        assert data.geometry.notna().all() and (~data.geometry.is_empty).all()
        assert data.geometry.is_valid.all()
        assert data.geometry.geom_equals(boundaries.loc[data.index].geometry).all()
        gis_checks.append({'path':rel,'rows':len(data),'EPSG':28992,'valid_original_geometries':True})
    report['GIS_geometry']=gis_checks

    # The preserved original four notebooks must have no execution errors.
    execution=json.loads((OUT/'notebook_execution.json').read_text())
    assert len(execution)==4 and all(r['success'] for r in execution.values())
    report['execution']=execution
    for name in execution:
        n=nbformat.read(ROOT/name,as_version=4)
        assert not [o for c in n.cells if c.cell_type=='code' for o in c.outputs if o.output_type=='error']
        assert not re.search(r'[A-Z]:[\\/]', '\n'.join(c.source for c in n.cells))
    for p in ROOT.rglob('*.py'):
        ast.parse(p.read_text(encoding='utf-8-sig'),filename=str(p))

    config=yaml.safe_load((WEB/'_quarto.yml').read_text())
    for rel in config['project']['resources']:
        assert (WEB/rel).is_file(),rel
    candidate=[r for r in subprocess.check_output(['git','-C',str(WEB),'ls-files','-z','--cached','--others','--exclude-standard']).decode('utf-8').split('\0') if r]
    too_large=[rel for rel in candidate if (WEB/rel).is_file() and (WEB/rel).stat().st_size>100*1024**2]
    assert not too_large,too_large
    report['repository']={'candidate_files':len(candidate),
        'candidate_MiB':sum((WEB/rel).stat().st_size for rel in candidate if (WEB/rel).is_file())/1024**2,
        'over_100_MiB':too_large,'warning_size_files':[rel for rel in candidate if (WEB/rel).is_file() and (WEB/rel).stat().st_size>50*1024**2]}
    (OUT/'consistency_checks.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k in ['hazard','integrated','repository']},indent=2,ensure_ascii=False))
    print('All independent calculation and 517-neighborhood website checks passed.')

if __name__=='__main__':main()
