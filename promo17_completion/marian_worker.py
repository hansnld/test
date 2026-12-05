#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, os, time
from pathlib import Path
import common

def split_segments(source: str):
    parts=[];pos=0
    for m in common.PROTECTED_RE.finditer(source):
        if m.start()>pos: parts.append((False,source[pos:m.start()]))
        parts.append((True,m.group(0)));pos=m.end()
    if pos<len(source):parts.append((False,source[pos:]))
    return parts

class Engine:
    def __init__(self,model_dir:Path,target_tag:str):
        import torch
        from transformers import MarianMTModel, MarianTokenizer
        self.torch=torch; self.tag=target_tag
        self.tokenizer=MarianTokenizer.from_pretrained(str(model_dir),local_files_only=True)
        self.model=MarianMTModel.from_pretrained(str(model_dir),local_files_only=True)
        self.model.eval(); torch.set_num_threads(max(2,min(4,os.cpu_count() or 2)))
        supported=set(self.tokenizer.supported_language_codes or [])
        self.prefix=f">>{target_tag}<<" if f">>{target_tag}<<" in supported else ""
        if not self.prefix: raise RuntimeError(f"target tag {target_tag} unsupported: {sorted(supported)}")
    def batch(self,texts:list[str],batch_size:int=8)->list[str]:
        if not texts:return []
        out=[]
        for i in range(0,len(texts),batch_size):
            chunk=[(self.prefix+" "+x).strip() for x in texts[i:i+batch_size]]
            q=self.tokenizer(chunk,return_tensors="pt",padding=True,truncation=True,max_length=512)
            with self.torch.inference_mode():
                g=self.model.generate(**q,max_new_tokens=512,num_beams=2,do_sample=False,repetition_penalty=1.08)
            out.extend(x.strip() for x in self.tokenizer.batch_decode(g,skip_special_tokens=True))
        return out
    def translate_one(self,source:str)->str:
        masked,mapping=common.mask_text(source,0)
        raw=self.batch([masked],1)[0]
        restored=common.restore_markers(raw,mapping)
        if restored is not None and not common.contract_errors(source,restored):
            return common.normalize_digits(restored)
        parts=split_segments(source)
        plain=[p for prot,p in parts if not prot and p.strip()]
        trans=iter(self.batch(plain,4))
        assembled=[]
        for prot,p in parts:
            if prot:assembled.append(p)
            elif p.strip():assembled.append(next(trans))
            else:assembled.append(p)
        target="".join(assembled).strip()
        errs=common.contract_errors(source,target)
        if errs: raise RuntimeError(f"protected-token restoration failed: {errs}: {source[:160]}")
        return common.normalize_digits(target)
    def translate_many(self,sources:list[str])->dict[str,str]:
        result={};pending=[];meta=[]
        for source in sources:
            masked,mapping=common.mask_text(source,0);pending.append(masked);meta.append((source,mapping))
        raw=self.batch(pending,8)
        for translated,(source,mapping) in zip(raw,meta):
            target=common.restore_markers(translated,mapping)
            if target is None or common.contract_errors(source,target):target=self.translate_one(source)
            result[source]=common.normalize_digits(target.strip())
        return result

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--locale",required=True);ap.add_argument("--target-tag",required=True)
    ap.add_argument("--model-dir",required=True);ap.add_argument("--output-root",required=True)
    ap.add_argument("--proxy-note",default="")
    args=ap.parse_args();started=time.time();payload=common.load_payload()
    fields=payload["reference"]["fields"];partial=payload.get("partial_targets",{}).get(args.locale,{})
    need=[];seen=set()
    for f in fields:
        if f["kind"] not in {"public_text","shared_ui"} or f["field_id"] in partial:continue
        if f["source_text"] not in seen:seen.add(f["source_text"]);need.append(f["source_text"])
    engine=Engine(Path(args.model_dir),args.target_tag);by_source=engine.translate_many(need)
    targets=dict(partial)
    for f in fields:
        if f["kind"] in {"public_text","shared_ui"} and f["field_id"] not in targets:
            targets[f["field_id"]]=by_source[f["source_text"]]
    note=("; "+args.proxy_note) if args.proxy_note else ""
    common.write_locale_output(
        payload,args.locale,targets,
        {"type":"OPUS Marian neural translation","target_tag":args.target_tag,
         "method":"direct family-aware multilingual neural translation with protected-token masking and deterministic technical validation"+note,
         "elapsed_seconds":round(time.time()-started,2)},
        "complete AI translation plus structural and technical validation; native-human review pending",
        Path(args.output_root),
    )
    print(json.dumps({"locale":args.locale,"result":"PASS","target_tag":args.target_tag,"translated_unique_sources":len(need),"partial_fields_reused":len(partial),"seconds":round(time.time()-started,2)}))
if __name__=="__main__":main()
