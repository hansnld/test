#!/usr/bin/env python3
from __future__ import annotations
import base64, bz2, collections, json, re
from pathlib import Path
from typing import Any

ROOT=Path(__file__).resolve().parent
PROTECTED_NAMES=[
"WINLUMA","Winluma","Dreams","Slogan Studio","Jumping Jack","Pink Dot",
"Royal Crown Deluxe","Royal Crown","Royal Vault","AFTERTRACE","DOUBLE",
"FULL CLAIM","UNLOCKER","W1","AD50","YouTube","Mystery Prize","Mystery Prizes",
"Winners Club","Winner of Winners","Uitmail",
]
PROTECTED_NAMES.sort(key=len,reverse=True)
URL_RE=re.compile(r"(?:https?://|mailto:)[^<>\s\"\]]+",re.I)
EMAIL_RE=re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}",re.I)
PLACEHOLDER_RE=re.compile(r"\{\{[^{}\n]+\}\}|\{[A-Za-z_][A-Za-z0-9_.:-]*\}|(?<![A-Za-z0-9_]):[A-Za-z_][A-Za-z0-9_]*\b|%%|%(?:[1-9][0-9]*\$)?[-+0#']*(?:[0-9]+|\*)?(?:\.(?:[0-9]+|\*))?[bcdeEfFgGosuxXdi]")
HTML_RE=re.compile(r"</?[A-Za-z][A-Za-z0-9-]*(?:\s+[^<>]*?)?\s*/?>|&[A-Za-z0-9#]+;")
TIMEZONE_RE=re.compile(r"\b(?:Africa|America|Antarctica|Asia|Atlantic|Australia|Europe|Indian|Pacific)/[A-Za-z_]+(?:/[A-Za-z_]+)?\b")
DATE_RE=re.compile(r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?)?")
NUMBER_RE=re.compile(r"(?:[€$£]\s*)?\d+(?:[.,]\d+)*(?:\s*%|\s*(?:EUR|USD|MiB|KiB))?")
FIXED_RE=re.compile(r"\b(?:W1|AD50|HH:MM)\b")
NAME_RE=re.compile("|".join(re.escape(x) for x in PROTECTED_NAMES),re.I)
PATTERNS=[URL_RE,EMAIL_RE,PLACEHOLDER_RE,HTML_RE,TIMEZONE_RE,DATE_RE,NUMBER_RE,FIXED_RE,NAME_RE]
EXPECTED_KEYS={"id","locale","source_sha256","target","status","note"}

def load_payload()->dict[str,Any]:
    parts=sorted(ROOT.glob("payload.part*.b64"))
    if not parts: raise FileNotFoundError("No payload parts found")
    encoded="".join(p.read_text(encoding="ascii").strip() for p in parts)
    payload=json.loads(bz2.decompress(base64.b64decode(encoded)).decode("utf-8"))
    compact=payload.pop("rows_compact",None)
    if compact is not None:
        expanded=[]
        for item in compact:
            row={"id":item[0],"english":item[1],"source_sha256":item[2],"protected":item[3] or {}}
            if len(item)>4 and item[4]: row["priority_topic"]=item[4]
            expanded.append(row)
        payload["rows"]=expanded
    return payload

def collect_tokens(row:dict[str,Any],source:str)->list[str]:
    tokens=[]
    protected=row.get("protected") or {}
    for value in protected.values():
        if isinstance(value,list):
            tokens.extend(x for x in value if isinstance(x,str) and x)
    for pattern in PATTERNS:
        tokens.extend(m.group(0) for m in pattern.finditer(source))
    if "\n" in source: tokens.append("\n")
    return sorted(set(tokens),key=lambda x:(-len(x),x))

def mask_source(source:str,tokens:list[str],variant:int=0)->tuple[str,dict[str,str]]:
    if not tokens:return source,{}
    pattern=re.compile("|".join(re.escape(t) for t in tokens))
    mapping={}
    prefixes=("ZXQ","XQZ","PHX")
    prefix=prefixes[variant%len(prefixes)]
    def repl(match):
        marker=f"{prefix}{len(mapping):04d}{prefix[::-1]}"
        mapping[marker]=match.group(0)
        return marker
    return pattern.sub(repl,source),mapping

def marker_pattern(marker:str)->re.Pattern[str]:
    pieces=[]
    for ch in marker:
        if ch.isalnum():
            pieces.append(re.escape(ch));pieces.append(r"[\s\-_.,:;]*")
        else:pieces.append(re.escape(ch))
    return re.compile("".join(pieces),re.I)

def restore_markers(text:str,mapping:dict[str,str])->str|None:
    result=text
    for marker,original in mapping.items():
        if marker in result:
            result=result.replace(marker,original);continue
        found=marker_pattern(marker).search(result)
        if not found:return None
        result=result[:found.start()]+original+result[found.end():]
    return result.strip()

def numeric_signature(text:str)->collections.Counter[str]:
    return collections.Counter(re.findall(r"\d+",text))

def target_contract_ok(source:str,target:str,tokens:list[str])->bool:
    if not isinstance(target,str) or not target.strip():return False
    if source.count("\n")!=target.count("\n"):return False
    if numeric_signature(source)!=numeric_signature(target):return False
    for token in tokens:
        if token=="\n":continue
        if source.count(token)!=target.count(token):return False
    return True

def split_around_tokens(source:str,tokens:list[str])->list[tuple[bool,str]]:
    if not tokens:return [(False,source)]
    pattern=re.compile("|".join(re.escape(t) for t in tokens))
    parts=[];pos=0
    for match in pattern.finditer(source):
        if match.start()>pos:parts.append((False,source[pos:match.start()]))
        parts.append((True,match.group(0)));pos=match.end()
    if pos<len(source):parts.append((False,source[pos:]))
    return parts

def contains_translatable_letters(source:str,tokens:list[str])->bool:
    remainder=source
    for token in tokens:remainder=remainder.replace(token," ")
    return bool(re.search(r"[A-Za-zÀ-ÖØ-öø-ÿĀ-žА-Яа-я]",remainder))

def source_identical_note(payload:dict[str,Any],locale:str,target:str)->str:
    return payload["note_templates"][locale].format(term=target.replace("\n"," / "))

def read_records(path:Path)->list[dict[str,str]]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8-sig").splitlines() if x.strip()]

def write_records(path:Path,records:list[dict[str,str]])->None:
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",encoding="utf-8",newline="\n") as f:
        for record in records:
            f.write(json.dumps(record,ensure_ascii=False,separators=(",",":"))+"\n")

def validate_six_field(payload:dict[str,Any],locale:str,records:list[dict[str,str]])->list[str]:
    expected={r["id"]:r for r in payload["rows"]}
    errors=[];seen=set()
    for number,record in enumerate(records,1):
        if set(record)!=EXPECTED_KEYS or not all(isinstance(v,str) for v in record.values()):
            errors.append(f"line {number}: invalid six-field record");continue
        fid=record["id"]
        if fid not in expected or fid in seen:
            errors.append(f"{fid}: unknown or duplicate");continue
        seen.add(fid);source=expected[fid]
        if record["locale"]!=locale or record["source_sha256"]!=source["source_sha256"]:
            errors.append(f"{fid}: identity mismatch")
        if record["status"]!="draft" or not record["target"].strip():
            errors.append(f"{fid}: incomplete draft")
        tokens=collect_tokens(source,source["english"])
        if not target_contract_ok(source["english"],record["target"],tokens):
            errors.append(f"{fid}: technical contract mismatch")
        if record["target"].strip().casefold()==source["english"].strip().casefold() and not record["note"].strip():
            errors.append(f"{fid}: source-identical without note")
    for fid in expected:
        if fid not in seen:errors.append(f"{fid}: missing")
    return errors
