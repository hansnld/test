#!/usr/bin/env python3
import argparse, hashlib, json, os, re, time
from collections import Counter
from pathlib import Path

import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

PROTECTED_RE = re.compile(
    r"https?://[^\s<>]+|www\.[^\s<>]+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|"
    r"</?[^>]+>|&[A-Za-z0-9#]+;|\{[^{}\n]+\}|"
    r"%(?:\d+\$)?[-+#0 ']*\d*(?:\.\d+)?[bcdeEfFgGiosuxX]|"
    r"(?<!\w)(?:[€$£¥]\s*)?\d+(?:[.,:]\d+)*(?:\s*%|\s*(?:EUR|USD|GBP))?(?!\w)|"
    r"(?<!\w)(?:WINLUMA|Winluma)(?!\w)|"
    r"(?<!\w)(?:UTC|CET|CEST|Europe/Amsterdam)(?!\w)|"
    r"(?<!\w)(?:/[A-Za-z0-9._~!$&'()*+,;=:@%-]+){2,}/?"
)
SENTINEL_RE = re.compile(r"ZXQPH\d{4}QXZ", re.I)
SCRIPT_PATTERNS = {
    'thaana': re.compile(r'[\u0780-\u07BF]'),
    'arabic': re.compile(r'[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]'),
    'cjk': re.compile(r'[\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF]'),
    'latin': re.compile(r'[A-Za-zÀ-ÖØ-öø-ÿĀ-ž]'),
}
LETTER_RE = re.compile(r'[^\W\d_]', re.UNICODE)


def mask_text(text):
    tokens=[]
    def repl(m):
        marker=f'ZXQPH{len(tokens):04d}QXZ'; tokens.append(m.group(0)); return marker
    return PROTECTED_RE.sub(repl,text), tokens


def restore_text(text,tokens):
    out=text
    for i,token in enumerate(tokens):
        marker=f'ZXQPH{i:04d}QXZ'
        flexible=r'\s*'.join(re.escape(ch) for ch in marker)
        out,n=re.subn(flexible,lambda _m,t=token:t,out,count=1,flags=re.I)
        if n!=1: return None
    if SENTINEL_RE.search(out): return None
    return out


def script_score(text, script):
    letters=LETTER_RE.findall(text)
    if not letters: return 1.0
    return len(SCRIPT_PATTERNS[script].findall(text))/max(1,len(letters))


def model_fingerprint(model_dir):
    h=hashlib.sha256()
    root=Path(model_dir)
    files=[]
    if root.exists():
        files=sorted(p for p in root.rglob('*') if p.is_file() and p.suffix in {'.bin','.safetensors','.json','.model','.spm'})
    for p in files:
        h.update(str(p.relative_to(root)).encode())
        with open(p,'rb') as f:
            while True:
                b=f.read(1024*1024)
                if not b: break
                h.update(b)
    return h.hexdigest() if files else 'huggingface-cache'


def generate(model, tokenizer, texts, batch_size, max_new_tokens, beams):
    out=[]
    device=next(model.parameters()).device
    for start in range(0,len(texts),batch_size):
        batch=texts[start:start+batch_size]
        enc=tokenizer(batch,return_tensors='pt',padding=True,truncation=True,max_length=512)
        enc={k:v.to(device) for k,v in enc.items()}
        with torch.inference_mode():
            gen=model.generate(**enc,max_new_tokens=max_new_tokens,num_beams=beams,
                               repetition_penalty=1.08,no_repeat_ngram_size=3,
                               early_stopping=True)
        out.extend(tokenizer.batch_decode(gen,skip_special_tokens=True,clean_up_tokenization_spaces=False))
    return out


def choose_prefix(model,tokenizer,texts,candidates,script,max_new_tokens,beams):
    probes=[t for t in texts if 12<=len(t)<=100][:12]
    scored=[]
    for prefix in candidates:
        raw=generate(model,tokenizer,[prefix+t for t in probes],min(6,len(probes)),min(96,max_new_tokens),beams)
        scores=[script_score(x,script) for x in raw]
        identical=sum(x.strip().casefold()==t.strip().casefold() for x,t in zip(raw,probes))
        empty=sum(not x.strip() for x in raw)
        scored.append({'prefix':prefix,'score':sum(scores)/max(1,len(scores)) - identical*0.05-empty*0.1,
                       'script_mean':sum(scores)/max(1,len(scores)),'identical':identical,'samples':raw[:3]})
    scored.sort(key=lambda x:x['score'],reverse=True)
    return scored[0]['prefix'],scored


def translate_piecewise(model,tokenizer,text,prefix,batch_size,max_new_tokens,beams):
    parts=[]; last=0
    for m in PROTECTED_RE.finditer(text):
        parts.append((False,text[last:m.start()])); parts.append((True,m.group(0))); last=m.end()
    parts.append((False,text[last:]))
    indices=[]; values=[]
    for i,(prot,val) in enumerate(parts):
        if not prot and val.strip(): indices.append(i); values.append(prefix+val)
    translated=generate(model,tokenizer,values,batch_size,max_new_tokens,beams) if values else []
    mapping={i:v for i,v in zip(indices,translated)}
    out=[]
    for i,(prot,val) in enumerate(parts):
        if prot: out.append(val)
        elif i in mapping:
            x=mapping[i]
            out.append(val[:len(val)-len(val.lstrip())]+x.strip()+val[len(val.rstrip()):])
        else: out.append(val)
    return ''.join(out)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--sources',required=True)
    ap.add_argument('--model',required=True)
    ap.add_argument('--locale',required=True)
    ap.add_argument('--script',choices=SCRIPT_PATTERNS,required=True)
    ap.add_argument('--prefix-candidates',default='')
    ap.add_argument('--batch-size',type=int,default=12)
    ap.add_argument('--max-new-tokens',type=int,default=180)
    ap.add_argument('--beams',type=int,default=2)
    ap.add_argument('--output',required=True)
    args=ap.parse_args()

    torch.set_num_threads(max(1,min(4,os.cpu_count() or 2)))
    sources=json.loads(Path(args.sources).read_text(encoding='utf-8'))
    unique=list(dict.fromkeys(r['e'] for r in sources))
    tokenizer=AutoTokenizer.from_pretrained(args.model,use_fast=False)
    model=AutoModelForSeq2SeqLM.from_pretrained(args.model,low_cpu_mem_usage=True)
    model.eval()
    candidates=args.prefix_candidates.split('|||') if args.prefix_candidates else ['']
    prefix,probe=choose_prefix(model,tokenizer,unique,candidates,args.script,args.max_new_tokens,args.beams)

    prepared=[]
    for text in unique:
        masked,tokens=mask_text(text); prepared.append((text,masked,tokens))
    prepared.sort(key=lambda x:len(x[1]))
    inputs=[prefix+x[1] for x in prepared]
    start=time.time()
    raw=generate(model,tokenizer,inputs,args.batch_size,args.max_new_tokens,args.beams)
    translations={}; failures=[]
    for (source,masked,tokens),value in zip(prepared,raw):
        restored=restore_text(value,tokens)
        if restored is None:
            restored=translate_piecewise(model,tokenizer,source,prefix,args.batch_size,args.max_new_tokens,args.beams)
        restored=source[:len(source)-len(source.lstrip())]+restored.strip()+source[len(source.rstrip()):]
        src=Counter(PROTECTED_RE.findall(source)); tgt=Counter(PROTECTED_RE.findall(restored))
        missing=[x for x,n in src.items() if tgt[x]<n]
        if missing: failures.append({'source':source,'target':restored,'missing':missing})
        translations[source]=restored

    records=[{'source_id':r['i'],'target':translations[r['e']],'locale':args.locale,
              'engine':'transformers-seq2seq','model':args.model,'prefix':prefix} for r in sources]
    metrics={
        'locale':args.locale,'model':args.model,'prefix':prefix,'prefix_probe':probe,
        'source_count':len(sources),'unique_source_count':len(unique),
        'identical_count':sum(translations[x].strip().casefold()==x.strip().casefold() for x in unique),
        'expected_script':args.script,
        'script_mean':sum(script_score(translations[x],args.script) for x in unique)/len(unique),
        'protected_token_failures':failures,'elapsed_seconds':round(time.time()-start,3),
        'records':records,
    }
    Path(args.output).parent.mkdir(parents=True,exist_ok=True)
    Path(args.output).write_text(json.dumps(metrics,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    print(json.dumps({k:metrics[k] for k in ('locale','model','prefix','source_count','identical_count','script_mean','elapsed_seconds')},ensure_ascii=False),flush=True)

if __name__=='__main__': main()
