#!/usr/bin/env python3
from __future__ import annotations
import argparse,json,os,time
from pathlib import Path
import common

CLARIFIED={
"dreams:en-operations:notification_appointment_reminder":
"An agreed appointment is approaching. Sign in to check the scheduled appointment time and the latest details."
}

class Engine:
    def __init__(self,model_dir:Path,target_code:str):
        import ctranslate2
        import sentencepiece as spm
        self.code=target_code
        self.sp=spm.SentencePieceProcessor(model_file=str(model_dir/"sentencepiece.bpe.model"))
        self.translator=ctranslate2.Translator(str(model_dir),device="cpu",compute_type="int8",
            inter_threads=1,intra_threads=max(2,min(4,os.cpu_count() or 2)))
    def batch(self,texts:list[str],batch_size:int=24)->list[str]:
        if not texts:return []
        out=[]
        for start in range(0,len(texts),batch_size):
            chunk=texts[start:start+batch_size]
            tokens=[["__en__"]+self.sp.encode(t,out_type=str) for t in chunk]
            prefixes=[[f"__{self.code}__"] for _ in chunk]
            results=self.translator.translate_batch(tokens,target_prefix=prefixes,beam_size=2,
                max_decoding_length=768,batch_type="tokens",max_batch_size=2048)
            for result in results:
                hyp=result.hypotheses[0]
                if hyp and hyp[0]==f"__{self.code}__":hyp=hyp[1:]
                out.append(self.sp.decode(hyp).strip())
        return out
    def segmented(self,source:str,tokens:list[str])->str:
        parts=common.split_around_tokens(source,tokens)
        plain=[p for protected,p in parts if not protected and p.strip()]
        translated=iter(self.batch(plain,8))
        assembled=[]
        for protected,p in parts:
            if protected:assembled.append(p)
            elif p.strip():assembled.append(next(translated))
            else:assembled.append(p)
        return "".join(assembled).strip()

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--locale",required=True);ap.add_argument("--target-code",required=True)
    ap.add_argument("--model-dir",required=True,type=Path);ap.add_argument("--output-root",required=True,type=Path)
    args=ap.parse_args();started=time.time();payload=common.load_payload();rows=payload["rows"]
    partial=payload.get("partial_targets",{}).get(args.locale,{})
    targets={};reused=rejected=preserved=0
    for row in rows:
        candidate=partial.get(row["id"])
        if not candidate:continue
        tokens=common.collect_tokens(row,row["english"])
        if common.target_contract_ok(row["english"],candidate,tokens):
            targets[row["id"]]=candidate.strip();reused+=1
        else:rejected+=1
    jobs={};id_to_source={}
    for row in rows:
        if row["id"] in targets:continue
        model_source=CLARIFIED.get(row["id"],row["english"])
        model_tokens=common.collect_tokens(row,model_source)
        contract_tokens=common.collect_tokens(row,row["english"])
        if not common.contains_translatable_letters(model_source,model_tokens):
            targets[row["id"]]=row["english"];preserved+=1;continue
        jobs.setdefault(model_source,{"model_source":model_source,"contract_source":row["english"],
            "model_tokens":model_tokens,"contract_tokens":contract_tokens,"ids":[]})
        jobs[model_source]["ids"].append(row["id"]);id_to_source[row["id"]]=model_source
    engine=Engine(args.model_dir,args.target_code)
    masked=[];meta=[]
    for key,job in jobs.items():
        text,mapping=common.mask_source(job["model_source"],job["model_tokens"],0)
        masked.append(text);meta.append((key,mapping))
    raw=engine.batch(masked,24);translated={};fallbacks=0;retries=0
    for output,(key,mapping) in zip(raw,meta):
        job=jobs[key];candidate=common.restore_markers(output,mapping)
        if candidate is None or not common.target_contract_ok(job["contract_source"],candidate,job["contract_tokens"]):
            candidate=None
            for variant in (1,2):
                retries+=1
                masked_one,map_one=common.mask_source(job["model_source"],job["model_tokens"],variant)
                restored=common.restore_markers(engine.batch([masked_one],1)[0],map_one)
                if restored is not None and common.target_contract_ok(job["contract_source"],restored,job["contract_tokens"]):
                    candidate=restored;break
            if candidate is None:
                fallbacks+=1
                candidate=engine.segmented(job["model_source"],job["model_tokens"])
                if not common.target_contract_ok(job["contract_source"],candidate,job["contract_tokens"]):
                    raise RuntimeError(f"contract failed after fallback: {key[:160]}")
        translated[key]=candidate.strip()
    records=[];identical=0
    for row in rows:
        target=targets.get(row["id"]) or translated[id_to_source[row["id"]]]
        tokens=common.collect_tokens(row,row["english"])
        if not common.target_contract_ok(row["english"],target,tokens):
            raise RuntimeError(f"final contract failed: {row['id']}")
        note=""
        if target.strip().casefold()==row["english"].strip().casefold():
            identical+=1;note=common.source_identical_note(payload,args.locale,target)
        records.append({"id":row["id"],"locale":args.locale,"source_sha256":row["source_sha256"],
            "target":target.strip(),"status":"draft","note":note})
    errors=common.validate_six_field(payload,args.locale,records)
    if errors:raise RuntimeError("\\n".join(errors[:20]))
    out=args.output_root/args.locale
    common.write_records(out/"translations.jsonl",records)
    qa={"locale":args.locale,"rows":len(records),"reused_exact_prior_rows":reused,
        "rejected_prior_rows":rejected,"preserved_nontranslatable_rows":preserved,
        "unique_model_jobs":len(jobs),"marker_retries":retries,"segmented_fallbacks":fallbacks,
        "source_identical_documented":identical,"elapsed_seconds":round(time.time()-started,2),
        "engine":"facebook/m2m100_418M CTranslate2 int8 beam 2",
        "meaning_review":"pending Qwen contextual review"}
    (out/"qa.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(qa,ensure_ascii=False))
if __name__=="__main__":main()
