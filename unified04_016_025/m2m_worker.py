#!/usr/bin/env python3
from __future__ import annotations
import argparse,json,os,time
from pathlib import Path
import common

# These paraphrases retain every frozen value and binding while removing the
# semantic ambiguities found during the owner review of languages 001-005.
CLARIFIED={
"dreams:en-operations:notification_appointment_reminder":
"An agreed appointment is approaching. Sign in to check the scheduled appointment time and the latest details.",
"dreams:en-operations:notification_fulfilment_confirmation":
"The person helping has told us which item they delivered or which service they performed. Sign in to confirm the item you received or the service that took place, or tell the team if something went wrong.",
"core.ach54.definition.a02":
"From the header, open the biggest prize competition that you are currently eligible to enter.",
"core.ach54.definition.a05":
"Read the entry instructions for a prize competition that you are eligible to enter.",
"core.ach54.reearn":
"So far, you have sign-ins on {current} of the {required} distinct days required within the last {window} days. Sign in on a different day to earn this point again.",
"core.ach54.sustained":
"At every daily check in the run, the system must find sign-ins on at least 28 distinct days among the previous 30 days.",
"v4.P33.section.03.paragraphs.03":
"Some dreams start moving with one phone call. Others take weeks of searching and several people working together. We can continue searching for one person while we give a different, new dream its first chance.",
"v4.C04.section.04.paragraphs.02":
"Sometimes a product you discover here comes from a business close to home. If you run a business yourself, the Amsterdam business page explains how offering a product as a prize and running a creative competition can introduce your business to people who share your interests.",
"core.today103.cash_bonus":
"Your cash bonus for {date} gives you a {percentage}% share of an eligible cash prize you win. A cash prize you win in a qualifying birthday round or through a qualifying Mystery Prize selection can still pay 100%.",
"core.reward54.birthday_help":
"These birthday offers match your account and have stock available. Each participating campaign can issue you only one coupon in each birthday year, while supplies last. Actual prizes have their own entry and judging rules.",
"core.public.game.reveal_title":
"Discover your result by revealing one prize at a time.",
"v4.E01.section.02.paragraphs.02":
"Your weekly cash bonus depends on your score when you earn it. Below 50 achievement points, DOUBLE doubles your usual cash percentage for the next result date shown in your account. At 50 points or more, FULL CLAIM gives you 100% for that next result date. If you win an eligible cash prize in the result round released on your confirmed birthday, it also pays 100%.",
"v4.P24.section.01.paragraphs.02":
"While the reward is active, you can choose twice as many base prizes as usual. Five base choices become ten, and ten become twenty. You can try for another favourite while your friend starts choosing prizes of their own.",
"v4.P22.h1":
"An eligible cash prize you win in your birthday round is worth 100%.",
"v4.P22.section.01.paragraphs.01":
"Celebrate by receiving 100% of an eligible cash prize you win in the result round released on your confirmed birthday, using the time zone on your account. Your usual achievement percentage can take the day off.",
"v4.P25.dek":
"There is room for a surprise in your next round. A Mystery Prize gives you its own extra choice. When the result arrives, you will discover which prize you were playing for and whether you won it. A cash prize you win through that Mystery choice pays 100%.",
"v4.C04.faq.01.answer":
"Look at WINLUMA’s current prize listings or the linked Uitmail promotions. Each listing tells you what you can win, the complete period during which the campaign runs, and how to enter.",
"v4.C07.section.05.paragraphs.01":
"Compare the three options for your project. What would it take to borrow or hire the tool, reserve a workspace in a workshop, or try an introductory session?",
"v4.P02.section.03.paragraphs.02":
"If you encounter a product that is unfamiliar to you, think about who would use it, what it makes easier, or what it lets someone do for the first time. Use the detail that interests you in your response. Submit it for that brief, then see how the published judging process works.",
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
    if errors:raise RuntimeError("\n".join(errors[:20]))
    out=args.output_root/args.locale
    common.write_records(out/"translations.jsonl",records)
    qa={"locale":args.locale,"rows":len(records),"reused_exact_prior_rows":reused,
        "rejected_prior_rows":rejected,"preserved_nontranslatable_rows":preserved,
        "unique_model_jobs":len(jobs),"marker_retries":retries,"segmented_fallbacks":fallbacks,
        "source_identical_documented":identical,"meaning_clarifications":len(CLARIFIED),
        "elapsed_seconds":round(time.time()-started,2),
        "engine":"facebook/m2m100_418M CTranslate2 int8 beam 2",
        "meaning_review":"meaning-sensitive source disambiguation applied; contextual review required before release"}
    (out/"qa.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(qa,ensure_ascii=False))
if __name__=="__main__":main()
