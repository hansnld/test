#!/usr/bin/env python3
from __future__ import annotations
import argparse,json,re,time,urllib.request
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
import common

def clean_json(text:str):
    text=text.strip()
    text=re.sub(r"^```(?:json)?\s*|\s*```$","",text,flags=re.I|re.S).strip()
    try:return json.loads(text)
    except Exception:
        a=text.find("{");b=text.rfind("}")
        if a>=0 and b>a:return json.loads(text[a:b+1])
        raise

class Client:
    def __init__(self,endpoint:str,profile:str,rules:list[str]):
        self.url=endpoint.rstrip("/")+"/v1/chat/completions";self.profile=profile;self.rules=rules
    def request(self,records:list[dict[str,str]],attempt:int=0)->dict[str,str]:
        instruction=(
            "Review the existing WINLUMA translations into "+self.profile+
            ". Keep a draft unchanged when it already conveys the frozen English exactly and naturally. "
            "Revise it only when meaning, scope, timing, conditions, register, grammar or idiom need correction. "
            "Do not shorten substantial text, invent facts, or add commentary. Preserve every placeholder, URL, "
            "email address, route, brand, amount, percentage, number and intentional line break exactly. "
            "Apply these meaning rules:\n- "+"\n- ".join(self.rules)+
            "\nReturn only one JSON object with property translations, an array of objects containing exactly id and target. "
            "Return every input id exactly once and in the same order.\nINPUT:\n"+
            json.dumps(records,ensure_ascii=False)
        )
        body={"model":"qwen","messages":[
            {"role":"system","content":"You are the senior WINLUMA website translator and contextual linguistic reviewer."},
            {"role":"user","content":instruction}],
            "temperature":0,"max_tokens":8192,"cache_prompt":True}
        req=urllib.request.Request(self.url,data=json.dumps(body,ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type":"application/json"})
        try:
            with urllib.request.urlopen(req,timeout=1800) as response:payload=json.load(response)
            parsed=clean_json(payload["choices"][0]["message"]["content"])
            rows=parsed.get("translations") if isinstance(parsed,dict) else None
            if not isinstance(rows,list):raise ValueError("missing translations array")
            expected=[x["id"] for x in records];result={}
            for row in rows:
                if not isinstance(row,dict) or set(row)!={"id","target"}:raise ValueError("invalid row schema")
                if row["id"] in result or row["id"] not in expected or not isinstance(row["target"],str) or not row["target"].strip():
                    raise ValueError("invalid id or target")
                result[row["id"]]=row["target"].strip()
            if list(result)!=expected:raise ValueError("id order mismatch")
            return result
        except Exception:
            if attempt<3:
                time.sleep(2**attempt);return self.request(records,attempt+1)
            raise

def pack(records,max_items=8,max_chars=6500):
    out=[];cur=[];chars=0
    for record in records:
        n=len(record["english"])+len(record["draft"])+len(record.get("context",""))
        if cur and (len(cur)>=max_items or chars+n>max_chars):
            out.append(cur);cur=[];chars=0
        cur.append(record);chars+=n
    if cur:out.append(cur)
    return out

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--locale",required=True);ap.add_argument("--endpoint",required=True)
    ap.add_argument("--input-root",required=True,type=Path);ap.add_argument("--output-root",required=True,type=Path)
    args=ap.parse_args();started=time.time();payload=common.load_payload()
    rows={r["id"]:r for r in payload["rows"]}
    candidates=list(args.input_root.rglob(f"{args.locale}/translations.jsonl"))
    if len(candidates)!=1:raise RuntimeError(f"expected one raw file, found {len(candidates)}")
    records=common.read_records(candidates[0]);by_id={r["id"]:r for r in records}
    review=[]
    for fid in payload["priority_ids"]:
        source=rows[fid]
        review.append({"id":fid,"topic":source.get("priority_topic",""),
            "english":source["english"],"draft":by_id[fid]["target"],
            "context":source.get("context",""),"audience":source.get("audience","")})
    batches=pack(review);client=Client(args.endpoint,payload["language_profiles"][args.locale],payload["meaning_rules"])
    outputs=[None]*len(batches);failures=[]
    def run(i,b):return i,client.request(b)
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures=[executor.submit(run,i,b) for i,b in enumerate(batches)]
        for future in as_completed(futures):
            try:
                i,res=future.result();outputs[i]=res
            except Exception as exc:
                failures.append(str(exc))
    changed=[];rejected=[];reviewed=0
    for batch,result in zip(batches,outputs):
        if result is None:continue
        for item in batch:
            fid=item["id"];candidate=result[fid].strip();source=rows[fid];current=by_id[fid]["target"]
            tokens=common.collect_tokens(source,source["english"])
            ratio=len(candidate)/max(1,len(source["english"]))
            if not common.target_contract_ok(source["english"],candidate,tokens) or (len(source["english"])>=100 and ratio<0.20):
                rejected.append(fid);continue
            reviewed+=1
            if candidate!=current:
                changed.append({"id":fid,"topic":item["topic"],"english":source["english"],
                    "before":current,"after":candidate})
                by_id[fid]["target"]=candidate
                if candidate.casefold()==source["english"].strip().casefold() and not by_id[fid]["note"]:
                    by_id[fid]["note"]=common.source_identical_note(payload,args.locale,candidate)
    ordered=[by_id[r["id"]] for r in payload["rows"]]
    errors=common.validate_six_field(payload,args.locale,ordered)
    if errors:raise RuntimeError("\\n".join(errors[:20]))
    out=args.output_root/args.locale
    common.write_records(out/"translations.jsonl",ordered)
    report={"locale":args.locale,"priority_fields":len(review),"reviewed_responses":reviewed,
        "changed_fields":len(changed),"rejected_invalid_revisions":len(rejected),
        "failed_batches":len(failures),"changes":changed,"rejected_ids":rejected,
        "elapsed_seconds":round(time.time()-started,2),
        "engine":"Qwen3-4B-Instruct-2507 Q4_K_M contextual review"}
    (out/"review.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k not in ("changes","rejected_ids")},ensure_ascii=False))
if __name__=="__main__":main()
