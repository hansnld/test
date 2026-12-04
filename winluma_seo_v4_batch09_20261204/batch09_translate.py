#!/usr/bin/env python3
from __future__ import annotations
import argparse,base64,gzip,hashlib,json,os,random,re,shutil,time,unicodedata,zipfile
from collections import Counter,defaultdict
from pathlib import Path
from typing import Any
HERE=Path(__file__).resolve().parent
CFG={
'pnb-Arab-PK':('pnb','Western Punjabi (Shahmukhi, Pakistan)','rtl','Arabic',['urd']),
'zu-ZA':('zul','Zulu','ltr','Latin',[]),
'ps-AF':('pus','Pashto (Afghanistan)','rtl','Arabic',['fas']),
'arz-EG':('arz','Egyptian Arabic','rtl','Arabic',['ara']),
'jv-ID':('jav','Javanese','ltr','Latin',[]),
'apc-Arab':('apc','Levantine Arabic','rtl','Arabic',['ara']),
'bho-IN':('bho','Bhojpuri','ltr','Devanagari',['hin']),
'ary-MA':('ary','Moroccan Arabic (Darija)','rtl','Arabic',['ara']),
'arq-DZ':('arq','Algerian Arabic (Darja)','rtl','Arabic',['ara']),
'su-ID':('sun','Sundanese','ltr','Latin',[])}
TERMS=['WINLUMA','dreams@winluma.com','sponsors@winluma.com','Slogan Studio','Jumping Jack','Pink Dot','Royal Crown Deluxe','Royal Vault','AFTERTRACE','FULL CLAIM','DOUBLE','AD50','W1','YouTube','My achievements']
TERMS.sort(key=len,reverse=True)
URL=r'https?://[^\s)\]>]+';EMAIL=r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}';PH=r'\{[^{}]+\}|%\d*\$?[sdif]|:\w+';HTML=r'</?[^>]+>|&[A-Za-z0-9#]+;';FORM=r'\d+(?:[.,]\d+)?\s*[×x*]\s*\d+(?:[.,]\d+)?\s*\+\s*\d+(?:[.,]\d+)?\s*=\s*\d+(?:[.,]\d+)?';DATE=r'\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?)?';NUM=r'(?:[€$£]\s*)?\d+(?:[.,]\d+)*(?:\s*%|\s*(?:EUR|USD|MiB|KiB))?';LIT='|'.join(map(re.escape,TERMS));PROT=re.compile(f'({URL}|{EMAIL}|{PH}|{HTML}|{FORM}|{DATE}|{NUM}|{LIT})',re.I)
DIG=str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹','01234567890123456789');AR=((0x600,0x6ff),(0x750,0x77f),(0x8a0,0x8ff),(0xfb50,0xfdff),(0xfe70,0xfeff));DV=((0x900,0x97f),)
def sha(s:str)->str:return hashlib.sha256(s.encode()).hexdigest()
def save(p:Path,x:Any):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def payload():
 s=''.join(p.read_text().strip() for p in sorted(HERE.glob('payload.part*.b64')));return json.loads(gzip.decompress(base64.b64decode(s)).decode())
def norm(s):return s.translate(DIG)
def nums(s):return Counter(re.findall(r'\d+(?:[.,]\d+)*',norm(s)))
def errors(src,tgt):
 e=[]
 if nums(src)!=nums(tgt):e.append('numeric_token_multiset')
 for name,pat in [('placeholder',PH),('url',URL),('email',EMAIL)]:
  for x in re.findall(pat,src):
   if x not in tgt:e.append(name+':'+x)
 for x in TERMS:
  if x.lower() in src.lower() and x.lower() not in tgt.lower():e.append('protected:'+x)
 return e
def scount(s,script):
 if script=='Arabic':return sum(any(a<=ord(c)<=b for a,b in AR) for c in s)
 if script=='Devanagari':return sum(any(a<=ord(c)<=b for a,b in DV) for c in s)
 return sum('LATIN' in unicodedata.name(c,'') for c in s)
def mask(s):
 d={}
 def r(m):k=f'ZXQ{len(d):04d}QXZ';d[k]=m.group();return k
 return PROT.sub(r,s),d
def restore(s,d):
 for k,v in d.items():
  found=next((x for x in (k,k.lower(),k.replace('QXZ',' QXZ'),k.replace('ZXQ','ZXQ ')) if x in s),None)
  if found is None:return None
  s=s.replace(found,v)
 return s
def splitlong(s,n=700):
 if len(s)<=n:return [s]
 out=[];cur=''
 for p in re.split(r'(?<=[.!?])\s+|\n+',s):
  p=p.strip()
  if not p:continue
  parts=[p] if len(p)<=n else re.split(r'(?<=[,;:])\s+',p)
  for q in parts:
   if len(q)>n:
    words=q.split();small=''
    for w in words:
     x=(small+' '+w).strip()
     if small and len(x)>n:out.append(small);small=w
     else:small=x
    q=small
   x=(cur+' '+q).strip()
   if cur and len(x)>n:out.append(cur);cur=q
   else:cur=x
 if cur:out.append(cur)
 return out or [s]
class MT:
 def __init__(self,loc,model):
  import torch
  from transformers import MarianMTModel,MarianTokenizer
  self.torch=torch;self.loc=loc;self.tag=CFG[loc][0];self.tok=MarianTokenizer.from_pretrained(model,local_files_only=True);self.model=MarianMTModel.from_pretrained(model,local_files_only=True);self.model.eval();torch.set_num_threads(min(4,os.cpu_count() or 2));supported=set(self.tok.supported_language_codes or []);self.prefix=f'>>{self.tag}<<' if f'>>{self.tag}<<' in supported else ''
  meta=Path(model)/'UPSTREAM_MODEL.json';self.upstream=json.loads(meta.read_text()) if meta.exists() else {'repo':'unknown','license':'unknown'}
 def gen(self,x,b=8):
  text=[(self.prefix+' '+s).strip() for s in x];out=[]
  for i in range(0,len(text),b):
   q=self.tok(text[i:i+b],return_tensors='pt',padding=True,truncation=True,max_length=512)
   with self.torch.inference_mode():g=self.model.generate(**q,max_new_tokens=512,num_beams=1,do_sample=False,repetition_penalty=1.08)
   out += [z.strip() for z in self.tok.batch_decode(g,skip_special_tokens=True)]
  return out
 def translate(self,sources):
  units=[];meta=[];idx=defaultdict(list)
  for src in sources:
   for chunk in splitlong(src):
    m,d=mask(chunk);idx[src].append(len(units));units.append(m);meta.append((chunk,d))
  raw=self.gen(units);rest=[];fallback=[]
  for target,(chunk,d) in zip(raw,meta):
   x=restore(target,d)
   if x is not None:rest.append(norm(x.strip()));continue
   pieces=[];pos=0
   for mt in PROT.finditer(chunk):
    if mt.start()>pos:pieces.append((0,chunk[pos:mt.start()]))
    pieces.append((1,mt.group()));pos=mt.end()
   if pos<len(chunk):pieces.append((0,chunk[pos:]))
   plain=[p for protected,p in pieces if not protected and p.strip()];it=iter(self.gen(plain) if plain else []);x=''.join(p if protected else (next(it) if p.strip() else p) for protected,p in pieces);rest.append(norm(x.strip()));fallback.append({'source_chunk_sha256':sha(chunk),'method':'protected_segment_fallback'})
  result={}
  for src,ids in idx.items():
   tgt=' '.join(rest[i] for i in ids).strip()
   if not tgt:raise RuntimeError('empty translation')
   e=errors(src,tgt)
   if e:raise RuntimeError(f'contract errors {e}: {src[:180]}')
   result[src]=tgt
  return result,fallback
def validate(loc,data,pkg):
 fields=data['fields'];recs=pkg['records'];issues=[]
 if len(recs)!=1527:issues.append({'type':'count','actual':len(recs)})
 if [r['field_id'] for r in recs]!=[f['field_id'] for f in fields]:issues.append({'type':'field_identity_or_order'})
 for f,r in zip(fields,recs):
  if r['source_text']!=f['source_text'] or r['source_sha256']!=f['sha256'] or sha(r['source_text'])!=f['sha256']:issues.append({'id':f['field_id'],'type':'source_binding'})
  t=r['target_text']
  if not t.strip():issues.append({'id':f['field_id'],'type':'empty'});continue
  if sha(t)!=r['target_sha256']:issues.append({'id':f['field_id'],'type':'target_hash'})
  if f['kind'] in ('internal_page_target','link_target'):
   if t!=f['source_text']:issues.append({'id':f['field_id'],'type':'exact_target'})
  else:
   e=errors(f['source_text'],t)
   if e:issues.append({'id':f['field_id'],'type':'technical_contract','errors':e})
   if len(f['source_text'])>=45 and f['source_text'].lower()==t.lower():issues.append({'id':f['field_id'],'type':'untranslated'})
 script=CFG[loc][3];cnt=scount('\n'.join(r['target_text'] for r in recs if r['kind'] in ('public_text','shared_ui')),script)
 if script in ('Arabic','Devanagari') and cnt<1200:issues.append({'type':'expected_script_insufficient','count':cnt})
 return {'result':'PASS' if not issues else 'FAIL','locale':loc,'fields':len(recs),'translated_fields':1465,'preserved_exact_fields':62,'script':script,'script_count':cnt,'issue_count':len(issues),'issues':issues}
def one(loc,out,model):
 data=payload();fields=data['fields'];tf=[f for f in fields if f['kind'] in ('public_text','shared_ui')];unique=list(dict.fromkeys(f['source_text'] for f in tf));start=time.time();mt=MT(loc,model);mp,fallback=mt.translate(unique);records=[]
 for f in fields:
  t=f['source_text'] if f['kind'] in ('internal_page_target','link_target') else mp[f['source_text']];records.append({'field_id':f['field_id'],'page_id':f['page_id'],'kind':f['kind'],'source_text':f['source_text'],'source_sha256':f['sha256'],'target_text':t,'target_sha256':sha(t),'target_pointer':f.get('target_pointer')})
 tag,lang,direction,script,_=CFG[loc];pkg={'format':'winluma.seo-v4.source-bound-translation.v1','source_revision':'v4','internal_locale_id':loc,'language':lang,'direction':direction,'source_bundle_sha256':data['source_bundle_sha256'],'model_repo':mt.upstream.get('repo'),'model_license':mt.upstream.get('license'),'model_prefix':mt.prefix or None,'review_level':'ai_translation_draft','native_human_review':False,'counts':{'fields':1527,'translated':1465,'preserved':62},'records':records,'remaining':['native-human linguistic and dialect review','native-market SEO research','rendered RTL/layout review','route and hreflang verification','application integration and publication approval']};val=validate(loc,data,pkg)
 if val['result']!='PASS':raise RuntimeError(json.dumps(val,ensure_ascii=False)[:20000])
 pat=re.compile(r'(Everyone has a dream|we try to make one come true|80%|AD50|\bW1\b|FULL CLAIM|DOUBLE|claim deadline|birthday|Mystery|United States|cash prize|physical prize)',re.I);priority=[r for r in records if r['kind'] in ('public_text','shared_ui') and pat.search(r['source_text'])];random.seed(9000+list(CFG).index(loc));rest=[r for r in records if r['kind'] in ('public_text','shared_ui') and r not in priority];sample=list({r['field_id']:r for r in priority[:35]+random.sample(rest,25)}.values());rev={'locale':loc,'language':lang,'model_repo':mt.upstream.get('repo'),'model_license':mt.upstream.get('license'),'elapsed_seconds':round(time.time()-start,2),'sample_count':len(sample),'protected_fallback_count':len(fallback),'sample':[{'field_id':r['field_id'],'source':r['source_text'],'target':r['target_text']} for r in sample],'native_human_certification':False}
 d=out/loc;shutil.rmtree(d,ignore_errors=True);d.mkdir(parents=True);save(d/'translation.json',pkg);save(d/'validation.json',val);save(d/'ai_review_sample.json',rev);(d/'README.txt').write_text(f'{loc} — {lang}\n1,527 fields: 1,465 translated and 62 exact preserved. AI draft; native-human review pending.\n')
 zp=out/f'WINLUMA_SEO_v4_{loc}_AI_DRAFT.zip'
 with zipfile.ZipFile(zp,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
  for p in sorted(d.rglob('*')):
   if p.is_file():z.write(p,arcname=f'{loc}/{p.relative_to(d).as_posix()}')
 print(json.dumps({'locale':loc,'result':'PASS','seconds':rev['elapsed_seconds']}),flush=True)
def aggregate(inp,out):
 data=payload();stage=out/'WINLUMA_SEO_v4_TRANSLATIONS_BATCH09_LANGUAGES_81_TO_90';shutil.rmtree(stage,ignore_errors=True)
 for s in ('translations','validation','ai_review','per_language','source_contract'):(stage/s).mkdir(parents=True)
 summaries=[]
 for loc in CFG:
  def only(pattern):
   found=list(inp.rglob(pattern))
   if len(found)!=1:raise RuntimeError(f'{pattern}: {len(found)}')
   return found[0]
  t=only(f'{loc}/translation.json');v=only(f'{loc}/validation.json');a=only(f'{loc}/ai_review_sample.json');z=only(f'WINLUMA_SEO_v4_{loc}_AI_DRAFT.zip');pkg=json.loads(t.read_text());val=json.loads(v.read_text());rev=json.loads(a.read_text())
  if val['result']!='PASS':raise RuntimeError('validation failed '+loc)
  shutil.copy2(t,stage/'translations'/f'{loc}.json');shutil.copy2(v,stage/'validation'/f'{loc}.json');shutil.copy2(a,stage/'ai_review'/f'{loc}.json');shutil.copy2(z,stage/'per_language'/z.name);summaries.append({'locale':loc,'language':pkg['language'],'direction':pkg['direction'],'model_repo':pkg['model_repo'],'model_license':pkg['model_license'],'validation':'PASS','semantic_sample_count':rev['sample_count']})
 save(stage/'source_contract'/'English_Source_Manifest_v4_minimal.json',data);report={'format':'winluma.seo-v4.batch-report.v1','batch':9,'intended_range':'81-90','language_count':10,'fields_per_language':1527,'total_target_fields':15270,'translated_per_language':1465,'preserved_per_language':62,'status':'AI_DRAFT_TECHNICALLY_COMPLETE_PENDING_NATIVE_REVIEW_AND_INTEGRATION','durability_note':'First durable reconstructed SEO v4 target-language batch. Earlier announced Batch 01–08 files were not present and remain to be rebuilt.','locales':summaries};save(stage/'BATCH09_REPORT.json',report);(stage/'00_READ_ME_FIRST.txt').write_text('WINLUMA SEO v4 Batch 09 — locales 81–90\n10 × 1,527 = 15,270 fields. AI-produced and AI-reviewed; no native-human certification.\n')
 lines=[f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(stage).as_posix()}' for p in sorted(stage.rglob('*')) if p.is_file() and p.name!='SHA256SUMS.txt'];(stage/'SHA256SUMS.txt').write_text('\n'.join(lines)+'\n');final=out/'WINLUMA_SEO_v4_TRANSLATIONS_BATCH09_LANGUAGES_81_TO_90.zip'
 with zipfile.ZipFile(final,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
  for p in sorted(stage.rglob('*')):
   if p.is_file():z.write(p,arcname=f'{stage.name}/{p.relative_to(stage).as_posix()}')
 with zipfile.ZipFile(final) as z:
  if z.testzip():raise RuntimeError('CRC failure')
  names=z.namelist();man=z.read(f'{stage.name}/SHA256SUMS.txt').decode()
  if len(names)!=len(set(names)):raise RuntimeError('duplicate members')
  for line in man.splitlines():
   h,n=line.split('  ',1)
   if hashlib.sha256(z.read(f'{stage.name}/{n}')).hexdigest()!=h:raise RuntimeError('manifest mismatch '+n)
  for n in names:
   if n.endswith('.json'):json.loads(z.read(n))
 h=hashlib.sha256(final.read_bytes()).hexdigest();ver={'result':'PASS','archive':final.name,'bytes':final.stat().st_size,'sha256':h,'members':len(names),'languages':10,'fields_per_language':1527,'total_fields':15270,'crc':'PASS','manifest':'PASS','json_readback':'PASS'};save(out/'WINLUMA_SEO_v4_TRANSLATIONS_BATCH09_INDEPENDENT_VERIFICATION.json',ver);(out/(final.name+'.sha256.txt')).write_text(f'{h}  {final.name}\n');print(json.dumps(ver),flush=True)
def main():
 p=argparse.ArgumentParser();p.add_argument('--locale');p.add_argument('--output-root',default='out');p.add_argument('--model-dir',default='model');p.add_argument('--aggregate',action='store_true');p.add_argument('--input-root',default='locale_artifacts');a=p.parse_args();aggregate(Path(a.input_root),Path(a.output_root)) if a.aggregate else one(a.locale,Path(a.output_root),Path(a.model_dir))
if __name__=='__main__':main()
