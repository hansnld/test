#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, re, time, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any
import common

PROFILES={
"pnb-Arab-PK":"Western Punjabi (Shahmukhi) as used in Pakistan. Use natural Shahmukhi Arabic script, not Gurmukhi and not Urdu.",
"pcm-NG":"Nigerian Pidgin. Use natural Nigerian Pidgin, not formal Standard English.",
"skr-Arab-PK":"Saraiki as used in Pakistan. Use natural Arabic-derived Saraiki script, not Urdu and not Punjabi.",
"bho-IN":"Bhojpuri. Use natural Bhojpuri in Devanagari, not standard Hindi.",
"hak-TW":"Taiwan Hakka. Use natural Hakka wording in Traditional Chinese characters, not Mandarin.",
"dv-MV":"Dhivehi of the Maldives. Use natural Thaana script.",
"ak-GH":"Akan (Twi) of Ghana. Use natural Akan/Twi in Latin script.",
"apc-Arab":"North Levantine Arabic. Use natural Levantine Arabic in Arabic script, not unrelated Modern Standard Arabic stock text.",
"ary-MA":"Moroccan Arabic (Darija). Use natural Moroccan Darija in Arabic script.",
"acm-IQ":"Mesopotamian Arabic as used in Iraq. Use natural Iraqi Arabic in Arabic script.",
"afb-Arab":"Gulf Arabic. Use natural Gulf Arabic in Arabic script.",
"aeb-TN":"Tunisian Arabic. Use natural Tunisian Arabic in Arabic script.",
"apd-SD":"Sudanese Arabic. Use natural Sudanese Arabic in Arabic script.",
}
def clean_json(text:str)->Any:
    text=text.strip()
    text=re.sub(r"^```(?:json)?\s*|\s*```$","",text,flags=re.I|re.S).strip()
    try:return json.loads(text)
    except Exception:
        a=text.find("{");b=text.rfind("}")
        if a>=0 and b>a:return json.loads(text[a:b+1])
        raise
class Client:
    def __init__(self,endpoint:str,locale:str):
        self.endpoint=endpoint.rstrip("/")+"/v1/chat/completions";self.locale=locale
    def request(self,records:list[dict[str,str]],attempt:int=0)->dict[str,str]:
        instruction=(
            "Translate every source completely and accurately into "+PROFILES[self.locale]+
            " Preserve every marker of the form ZXQ000QXZ exactly, including its letters and digits. "
            "Preserve quantities, conditions, timing, negation, present-versus-planned status, and the distinction between a genuine effort and a guarantee. "
            "WINLUMA participation is free. Do not invent facts, shorten substantial text, switch language, or add commentary. "
            "Return only one JSON object with property translations, an array of objects containing exactly id and target. "
            "Return every input id exactly once and in the same order.\nINPUT:\n"+json.dumps(records,ensure_ascii=False)
        )
        body={"model":"qwen","messages":[
            {"role":"system","content":"You are the senior WINLUMA website translator and linguistic reviewer. Produce publication-quality translation drafts while obeying the exact source contract."},
            {"role":"user","content":instruction}],"temperature":0,"max_tokens":8192,"cache_prompt":True}
        req=urllib.request.Request(self.endpoint,data=json.dumps(body,ensure_ascii=False).encode(),headers={"Content-Type":"application/json"})
        try:
            with urllib.request.urlopen(req,timeout=1800) as r:payload=json.load(r)
            parsed=clean_json(payload["choices"][0]["message"]["content"])
            rows=parsed.get("translations") if isinstance(parsed,dict) else None
            if not isinstance(rows,list):raise ValueError("missing translations array")
            expected=[x["id"] for x in records];result={}
            for row in rows:
                if not isinstance(row,dict) or set(row)!={"id","target"}:raise ValueError("invalid row schema")
                if row["id"] in result or row["id"] not in expected or not isinstance(row["target"],str) or not row["target"].strip():raise ValueError("invalid id/target")
                result[row["id"]]=row["target"].strip()
            if list(result)!=expected:raise ValueError(f"id mismatch {list(result)} != {expected}")
            return result
        except Exception:
            if attempt<3:
                time.sleep(2**attempt);return self.request(records,attempt+1)
            raise

def pack(records,max_items=14,max_chars=7000):
    out=[];cur=[];chars=0
    for r in records:
        n=len(r["source"])
        if cur and (len(cur)>=max_items or chars+n>max_chars):out.append(cur);cur=[];chars=0
        cur.append(r);chars+=n
    if cur:out.append(cur)
    return out

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--locale",required=True);ap.add_argument("--endpoint",required=True);ap.add_argument("--output-root",required=True)
    args=ap.parse_args()
    if args.locale not in PROFILES:raise SystemExit("unsupported Qwen locale")
    started=time.time();payload=common.load_payload();fields=payload["reference"]["fields"];partial=payload.get("partial_targets",{}).get(args.locale,{})
    unique={}
    for f in fields:
        if f["kind"] not in {"public_text","shared_ui"} or f["field_id"] in partial:continue
        unique.setdefault(f["source_text"],f"U{len(unique)+1:04d}")
    records=[];meta={}
    for source,identifier in unique.items():
        masked,mapping=common.mask_text(source,0);records.append({"id":identifier,"source":masked});meta[identifier]=(source,mapping)
    batches=pack(records);outputs=[None]*len(batches)
    def run(i,b):return i,Client(args.endpoint,args.locale).request(b)
    with ThreadPoolExecutor(max_workers=4) as ex:
        for fut in as_completed([ex.submit(run,i,b) for i,b in enumerate(batches)]):
            i,res=fut.result();outputs[i]=res
    by_source={};retry=Client(args.endpoint,args.locale)
    for batch,res in zip(batches,outputs):
        for rec in batch:
            identifier=rec["id"];source,mapping=meta[identifier]
            raw=res[identifier];target=common.restore_markers(raw,mapping)
            if target is None or common.contract_errors(source,target):
                single=retry.request([rec]);target=common.restore_markers(single[identifier],mapping)
            if target is None:raise RuntimeError(f"marker restoration failed {identifier}")
            errs=common.contract_errors(source,target)
            if errs:raise RuntimeError(f"technical contract failed {identifier}: {errs}")
            by_source[source]=common.normalize_digits(target.strip())
    targets=dict(partial)
    for f in fields:
        if f["kind"] in {"public_text","shared_ui"} and f["field_id"] not in targets:
            targets[f["field_id"]]=by_source[f["source_text"]]
    common.write_locale_output(
        payload,args.locale,targets,
        {"type":"Qwen multilingual translation","model":"Qwen/Qwen3-4B-Instruct-2507 Q4_K_M","language_profile":PROFILES[args.locale],
         "method":"complete locale-specific AI translation with protected-token masking, retry validation, and deterministic structural checks",
         "elapsed_seconds":round(time.time()-started,2)},
        "complete AI translation plus structural and technical validation; native-human review pending",
        Path(args.output_root),
    )
    print(json.dumps({"locale":args.locale,"result":"PASS","unique_sources":len(unique),"partial_fields_reused":len(partial),"seconds":round(time.time()-started,2)}))
if __name__=="__main__":main()
