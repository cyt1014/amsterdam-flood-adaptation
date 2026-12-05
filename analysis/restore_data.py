"""Restore the archived BAG snapshot; optionally download the 20 hazard tiles."""
from pathlib import Path
import argparse
import gzip
import hashlib
import json
import shutil
import tempfile
import urllib.request

ROOT=Path(__file__).resolve().parent

def sha(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rasters',action='store_true')
    args=parser.parse_args()
    archive=ROOT/'archives/bag'
    manifest=json.loads((archive/'manifest.json').read_text())
    target=ROOT/manifest['target']
    if not target.exists() or sha(target)!=manifest['sha256']:
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            compressed=Path(tmp)/'bag.gz'
            with compressed.open('wb') as dst:
                for part in manifest['parts']:
                    path=archive/part['name']
                    if sha(path)!=part['sha256']: raise ValueError(f'Archive checksum failed: {path.name}')
                    with path.open('rb') as src: shutil.copyfileobj(src,dst)
            restored=Path(tmp)/'bag.gpkg'
            with gzip.open(compressed,'rb') as src, restored.open('wb') as dst:
                shutil.copyfileobj(src,dst)
            if sha(restored)!=manifest['sha256']: raise ValueError('BAG snapshot checksum failed')
            restored.replace(target)
    print('BAG snapshot verified:',manifest['sha256'])
    if args.rasters:
        for item in json.loads((ROOT/'raster_download_manifest.json').read_text()):
            target=ROOT/item['path']
            target.parent.mkdir(parents=True,exist_ok=True)
            if target.exists() and sha(target)==item['sha256']:
                print('Verified:',target.name)
                continue
            temp=target.with_suffix('.download')
            try:
                with urllib.request.urlopen(item['url'],timeout=120) as src, temp.open('wb') as dst:
                    shutil.copyfileobj(src,dst,1024*1024)
                if sha(temp)!=item['sha256']: raise ValueError(f'Raster checksum failed: {target.name}')
                temp.replace(target)
                print('Downloaded and verified:',target.name)
            finally:
                temp.unlink(missing_ok=True)

if __name__=='__main__': main()
