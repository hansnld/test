#!/usr/bin/env python3
from __future__ import annotations
import argparse, hashlib, json, shutil, zipfile
from pathlib import Path
import common

def sha(path:Path)->str:
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--input-root",required=True);ap.add_argument("--output-root",required=True)
    args=ap.parse_args();inp=Path(args.input_root);out=Path(args.output_root);out.mkdir(parents=True,exist_ok=True)
    payload=common.load_payload();expected=[r["locale"] for r in payload["registry"] if r["locale"] not in set(payload["completed_locales"])]
    stage=out/"WINLUMA_PROMO17_REMAINING_78_COMPLETED";shutil.rmtree(stage,ignore_errors=True)
    for d in ("complete-page-sets","locale-json","validation","qa"):(stage/d).mkdir(parents=True,exist_ok=True)
    rows=[];missing=[]
    for locale in expected:
        zips=list(inp.rglob(f"WINLUMA_PROMO17_{locale}.zip"));translations=list(inp.rglob(f"{locale}/translation.json"));validations=list(inp.rglob(f"{locale}/validation.json"));qa=list(inp.rglob(f"{locale}/qa_sample.json"))
        if len(zips)!=1 or len(translations)!=1 or len(validations)!=1:
            missing.append({"locale":locale,"zips":len(zips),"translations":len(translations),"validations":len(validations)});continue
        z=zips[0];t=translations[0];v=validations[0];package=json.loads(t.read_text(encoding="utf-8"));validation=json.loads(v.read_text(encoding="utf-8"))
        if package["locale"]!=locale or package["fresh_page_drafts"]!=17 or package["assigned_pages"]!=17 or len(package["pages"])!=17 or len(package["bindings"])!=537:raise RuntimeError(f"package contract failed {locale}")
        if validation["result"]!="PASS" or validation["fields"]!=537 or validation["translated_fields"]!=517 or validation["protected_fields"]!=20:raise RuntimeError(f"validation failed {locale}: {validation}")
        with zipfile.ZipFile(z) as inner:
            if inner.testzip():raise RuntimeError(f"locale ZIP CRC failed {locale}")
        shutil.copy2(z,stage/"complete-page-sets"/z.name);shutil.copy2(t,stage/"locale-json"/f"{locale}.json");shutil.copy2(v,stage/"validation"/f"{locale}.json")
        if qa:shutil.copy2(qa[0],stage/"qa"/f"{locale}.json")
        rows.append({"locale":locale,"language":package["language"],"direction":package["direction"],"review_status":package["review_status"],"engine":package.get("engine"),"zip_sha256":sha(z),"warnings":validation["warning_count"]})
    if missing:raise RuntimeError("missing locale artifacts: "+json.dumps(missing))
    report={"format":"winluma.promo17.remaining-completion.v1","source_package_sha256":payload["source_package_sha256"],"expected_locales":len(expected),"completed_locales":len(rows),"pages_per_locale":17,"fields_per_locale":537,"translated_fields_per_locale":517,"protected_fields_per_locale":20,"total_new_complete_page_drafts":len(rows)*17,"total_new_source_bound_fields":len(rows)*537,"native_human_certification":False,"locales":rows}
    (stage/"COMPLETION_REPORT.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (stage/"00_READ_ME_FIRST.txt").write_text("WINLUMA Promo 17 — remaining 78 locales completed\n\nEach locale contains 17 source-bound page drafts, 517 translated text fields and 20 exact protected targets.\nThese are AI-produced and AI-reviewed drafts, not native-human certification.\nThe original package containing the first 31 complete locales remains separate and can be combined by the final merger.\n",encoding="utf-8")
    files=[p for p in sorted(stage.rglob("*")) if p.is_file() and p.name!="SHA256SUMS.txt"]
    (stage/"SHA256SUMS.txt").write_text("\n".join(f"{sha(p)}  {p.relative_to(stage).as_posix()}" for p in files)+"\n",encoding="utf-8")
    final=out/"WINLUMA_PROMO17_REMAINING_78_COMPLETED.zip"
    with zipfile.ZipFile(final,"w",zipfile.ZIP_DEFLATED,compresslevel=9,allowZip64=True) as zf:
        for p in sorted(stage.rglob("*")):
            if p.is_file():zf.write(p,arcname=f"{stage.name}/{p.relative_to(stage).as_posix()}")
    with zipfile.ZipFile(final) as zf:
        bad=zf.testzip()
        if bad:raise RuntimeError("final CRC "+bad)
        names=zf.namelist()
        if len(names)!=len(set(names)):raise RuntimeError("duplicate paths")
        for n in names:
            if n.endswith(".json"):json.loads(zf.read(n))
        manifest=zf.read(f"{stage.name}/SHA256SUMS.txt").decode()
        for line in manifest.splitlines():
            h,n=line.split("  ",1)
            if hashlib.sha256(zf.read(f"{stage.name}/{n}")).hexdigest()!=h:raise RuntimeError("manifest mismatch "+n)
    verification={"result":"PASS","archive":final.name,"bytes":final.stat().st_size,"sha256":sha(final),"members":len(names),"locales":len(rows),"pages":len(rows)*17,"source_bound_fields":len(rows)*537,"crc":"PASS","manifest":"PASS","json_readback":"PASS"}
    (out/"WINLUMA_PROMO17_REMAINING_78_VERIFICATION.json").write_text(json.dumps(verification,indent=2)+"\n",encoding="utf-8")
    (out/(final.name+".sha256.txt")).write_text(f"{verification['sha256']}  {final.name}\n",encoding="utf-8")
    print(json.dumps(verification))
if __name__=="__main__":main()
