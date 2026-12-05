#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, os, time
from pathlib import Path
import common

def split_segments(source: str):
    parts=[]; pos=0
    for m in common.PROTECTED_RE.finditer(source):
        if m.start()>pos: parts.append((False, source[pos:m.start()]))
        parts.append((True,m.group(0))); pos=m.end()
    if pos<len(source): parts.append((False,source[pos:]))
    return parts

class Engine:
    def __init__(self, model_dir: Path, target_code: str):
        import ctranslate2, sentencepiece as spm
        self.target_code=target_code
        self.sp=spm.SentencePieceProcessor(model_file=str(model_dir/"sentencepiece.bpe.model"))
        self.translator=ctranslate2.Translator(str(model_dir),device="cpu",compute_type="int8",inter_threads=1,intra_threads=max(2,min(4,os.cpu_count() or 2)))
    def batch(self,texts:list[str],batch_size:int=32)->list[str]:
        if not texts:return []
        out=[]
        for i in range(0,len(texts),batch_size):
            chunk=texts[i:i+batch_size]
            tokens=[["__en__"]+self.sp.encode(x,out_type=str) for x in chunk]
            prefixes=[[f"__{self.target_code}__"] for _ in chunk]
            res=self.translator.translate_batch(tokens,target_prefix=prefixes,beam_size=2,max_decoding_length=512,batch_type="tokens",max_batch_size=2048)
            for r in res:
                hyp=r.hypotheses[0]
                if hyp and hyp[0]==f"__{self.target_code}__": hyp=hyp[1:]
                out.append(self.sp.decode(hyp).strip())
        return out
    def translate_one(self,source:str)->str:
        masked,mapping=common.mask_text(source,0)
        raw=self.batch([masked],1)[0]
        restored=common.restore_markers(raw,mapping)
        if restored is not None and not common.contract_errors(source,restored):
            return common.normalize_digits(restored)
        parts=split_segments(source)
        plain=[p for prot,p in parts if not prot and p.strip()]
        translated=iter(self.batch(plain,8))
        assembled=[]
        for prot,p in parts:
            if prot: assembled.append(p)
            elif p.strip(): assembled.append(next(translated))
            else: assembled.append(p)
        target="".join(assembled).strip()
        errs=common.contract_errors(source,target)
        if errs: raise RuntimeError(f"protected-token restoration failed: {errs}: {source[:160]}")
        return common.normalize_digits(target)
    def translate_many(self,sources:list[str])->dict[str,str]:
        result={}; pending=[]; metadata=[]
        for source in sources:
            masked,mapping=common.mask_text(source,0)
            pending.append(masked); metadata.append((source,mapping))
        raw=self.batch(pending,24)
        for translated,(source,mapping) in zip(raw,metadata):
            restored=common.restore_markers(translated,mapping)
            if restored is None or common.contract_errors(source,restored):
                restored=self.translate_one(source)
            result[source]=common.normalize_digits(restored.strip())
        return result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--locale",required=True); ap.add_argument("--target-code",required=True)
    ap.add_argument("--model-dir",required=True); ap.add_argument("--output-root",required=True)
    args=ap.parse_args()
    started=time.time(); payload=common.load_payload()
    fields=payload["reference"]["fields"]; partial=payload.get("partial_targets",{}).get(args.locale,{})
    need=[]; seen=set()
    for f in fields:
        if f["kind"] not in {"public_text","shared_ui"} or f["field_id"] in partial: continue
        if f["source_text"] not in seen: seen.add(f["source_text"]); need.append(f["source_text"])
    engine=Engine(Path(args.model_dir),args.target_code)
    by_source=engine.translate_many(need)
    targets=dict(partial)
    for f in fields:
        if f["kind"] in {"public_text","shared_ui"} and f["field_id"] not in targets:
            targets[f["field_id"]]=by_source[f["source_text"]]
    common.write_locale_output(
        payload,args.locale,targets,
        {"type":"M2M100 CTranslate2 int8","model":"facebook/m2m100_418M","target_code":args.target_code,
         "method":"direct multilingual neural translation with protected-token masking and deterministic technical validation",
         "elapsed_seconds":round(time.time()-started,2)},
        "complete AI translation plus structural and technical validation; native-human review pending",
        Path(args.output_root),
    )
    print(json.dumps({"locale":args.locale,"result":"PASS","translated_unique_sources":len(need),"partial_fields_reused":len(partial),"seconds":round(time.time()-started,2)}))
if __name__=="__main__": main()
