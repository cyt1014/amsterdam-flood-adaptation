"""Compare existing local raw TIFFs with official object metadata, without edits.
Reads existing official dataset listing; retrieves only HTTP HEAD metadata.
S3 multipart ETag algorithm is tested against 5MiB parts, not assumed universal.
The semantic meaning of NoData cannot be inferred from these checksums.
"""
from pathlib import Path
import json,hashlib,concurrent.futures,requests,sys
sys.stdout.reconfigure(encoding="utf-8")
P=Path(__file__).resolve().parent
R=P.parents[1]
def main():
    listing=json.loads((P/"metadata/waterdepth_dataset_details.json").read_text(encoding="utf-8"))
    byname={Path(x["key"]).name:x for x in listing["files"]}
    def one(f):
        obj=byname[f.name]
        url="https://kea-nl-wateroverlast.nbg1.your-objectstorage.com/"+obj["key"]
        resp=requests.head(url,timeout=60);resp.raise_for_status()
        full=hashlib.md5();sha=hashlib.sha256();parts=[]
        with f.open("rb") as stream:
            for chunk in iter(lambda:stream.read(5*1024*1024),b""):
                full.update(chunk);sha.update(chunk);parts.append(hashlib.md5(chunk).digest())
        etag=resp.headers.get("ETag","").strip('"')
        multipart=hashlib.md5(b"".join(parts)).hexdigest()+"-"+str(len(parts)) if len(parts)>1 else full.hexdigest()
        return {"local_file":str(f.relative_to(R)),"url":url,"local_size":f.stat().st_size,"remote_size":obj["size_bytes"],"last_modified_api":obj["last_modified"],"last_modified_http":resp.headers.get("Last-Modified"),"remote_etag":etag,"local_md5":full.hexdigest(),"etag_equals_local_md5":etag==full.hexdigest(),"sha256":sha.hexdigest(),"local_etag_5mib_parts":multipart,"remote_etag_matches_local_5mib_parts":etag==multipart}
    files=sorted((R/"Amsterdam_python-selected/data/raw/pluvial_2026").glob("*.tif"))
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool: rows=list(pool.map(one,files))
    (P/"metadata/raw_raster_source_identity.json").write_text(json.dumps(rows,indent=2),encoding="utf-8")
    print("Verified byte counts:",sum(x["local_size"]==x["remote_size"] for x in rows),"of",len(rows))
    print("Matched single/multipart ETags:",sum(x["etag_equals_local_md5"] or x["remote_etag_matches_local_5mib_parts"] for x in rows),"of",len(rows))
if __name__=="__main__":main()
