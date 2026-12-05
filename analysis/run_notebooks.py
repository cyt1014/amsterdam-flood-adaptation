"""Run the four delivery notebooks in fresh kernels, in dependency order."""
from pathlib import Path
import argparse
import json
import time
import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parent
NOTEBOOKS = [
    'Amsterdam_python-selected/01_flood_hazard_analysis.ipynb',
    '02_building_exposure_analysis.ipynb',
    '03_social_vulnerability_analysis_v2.ipynb',
    '04_integrated_assessment_v2.ipynb',
]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--start', type=int, default=1, choices=range(1,5))
    args=parser.parse_args()
    reports=ROOT.parent/'delivery_review'
    reports.mkdir(exist_ok=True)
    status_file=reports/'notebook_execution.json'
    results=json.loads(status_file.read_text()) if status_file.exists() else {}
    for name in NOTEBOOKS[args.start-1:]:
        path=ROOT/name
        nb=nbformat.read(path,as_version=4)
        for c in nb.cells:
            if c.cell_type=='code':
                c.outputs=[]
                c.execution_count=None
        start=time.monotonic()
        def started(cell,cell_index,**kwargs):
            if cell.cell_type=='code':
                print(f'{path.name}: cell {cell_index} {cell.source.splitlines()[0][:90] if cell.source else "(empty)"}',flush=True)
        result={'notebook':name,'clean_kernel':True,'success':False}
        try:
            NotebookClient(nb, timeout=7200, kernel_name='python3',
                resources={'metadata':{'path':str(path.parent)}},
                on_cell_start=started, record_timing=True).execute()
            codes=[c for c in nb.cells if c.cell_type=='code' and c.source.strip()]
            assert not [o for c in codes for o in c.outputs if o.output_type=='error']
            assert [c.execution_count for c in codes]==list(range(1,len(codes)+1))
            result.update(success=True, code_cells=len(codes))
        except Exception as e:
            result['error']=str(e)
            raise
        finally:
            result['seconds']=round(time.monotonic()-start,2)
            nbformat.write(nb,path)
            results[name]=result
            status_file.write_text(json.dumps(results,indent=2),encoding='utf-8')
            print(json.dumps(result,ensure_ascii=False),flush=True)

if __name__=='__main__': main()
