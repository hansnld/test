#!/usr/bin/env python3
from __future__ import annotations
import argparse,hashlib,json,zipfile
from pathlib import Path
import common

def sha(data:bytes)->str:return hashlib.sha256(data).hexdigest()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--input-root",required=True,type=Path);ap.add_argument("--output-root",required=True,type=Path)
    args=ap.parse_args();payload=common.load_payload();args.output_root.mkdir(parents=True,exist_ok=True)
    all_records=[];qa={};reviews={}
    for locale in payload["locales"]:
        candidates=list(args.input_root.rglob(f"{locale}/translations.jsonl"))
        if len(candidates)!=1:raise RuntimeError(f"{locale}: expected one translation file, found {len(candidates)}")
        records=common.read_records(candidates[0])
        errors=common.validate_six_field(payload,locale,records)
        if errors:raise RuntimeError(f"{locale}: "+errors[0])
        by_id={r["id"]:r for r in records}
        ordered=[by_id[r["id"]] for r in payload["rows"]]
        all_records.extend(ordered)
        q=list(args.input_root.rglob(f"{locale}/qa.json"))
        r=list(args.input_root.rglob(f"{locale}/review.json"))
        qa[locale]=json.loads(q[0].read_text(encoding="utf-8")) if q else {}
        reviews[locale]=json.loads(r[0].read_text(encoding="utf-8")) if r else {}
    jsonl="".join(json.dumps(r,ensure_ascii=False,separators=(",",":"))+"\n" for r in all_records).encode("utf-8")
    manifest=(json.dumps(payload["manifest"],ensure_ascii=False,indent=2)+"\n").encode("utf-8")
    package=args.output_root/"WINLUMA_Unified04_Translations_016-025.zip"
    with zipfile.ZipFile(package,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        z.writestr("return.manifest.json",manifest);z.writestr("translations.jsonl",jsonl)
    with zipfile.ZipFile(package) as z:
        reread=[json.loads(x) for x in z.read("translations.jsonl").decode().splitlines() if x.strip()]
        if reread!=all_records:raise RuntimeError("ZIP read-back mismatch")
    report={"release_id":payload["release_id"],"locales":payload["locales"],
        "locale_count":len(payload["locales"]),"rows_per_locale":len(payload["rows"]),
        "total_rows":len(all_records),"distinct_pairs":len({(r["locale"],r["id"]) for r in all_records}),
        "zip_sha256":sha(package.read_bytes()),"translations_jsonl_sha256":sha(jsonl),
        "zip_readback":"PASS","qa_by_locale":qa,"review_by_locale":reviews}
    (args.output_root/"aggregate_report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k not in ("qa_by_locale","review_by_locale")},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
