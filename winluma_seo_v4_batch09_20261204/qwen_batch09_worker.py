#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
import zipfile
from collections import Counter, OrderedDict
from pathlib import Path
from typing import Any

from batch09_runner import compact_payload

HERE = Path(__file__).resolve().parent

LOCALES: dict[str, dict[str, Any]] = {
    "pnb-Arab-PK": {
        "language": "Western Punjabi in natural Shahmukhi Arabic script as used in Pakistan",
        "direction": "rtl", "script": "Arabic",
        "warning": "Use Punjabi vocabulary and grammar in Shahmukhi. Do not write Gurmukhi, Hindi, or generic Urdu.",
        "glossary": {"prize":"انعام","claim":"دعویٰ کرو","slogan":"نعرہ","Mystery Prize":"بھید والا انعام","birthday":"جنم دن","cash prize":"نقد انعام","physical prize":"مادی انعام","account":"اکاؤنٹ","participant":"حصہ لین والا","product":"پروڈکٹ","results":"نتیجے","profile":"پروفائل","verification":"تصدیق","sponsor":"سپانسر","help":"مدد","Check":"Check"},
    },
    "zu-ZA": {
        "language": "natural South African Zulu",
        "direction": "ltr", "script": "Latin",
        "warning": "Use idiomatic isiZulu, not English with Zulu prefixes and not Xhosa.",
        "glossary": {"prize":"umklomelo","claim":"cela umklomelo","slogan":"isiqubulo","Mystery Prize":"umklomelo oyimfihlakalo","birthday":"usuku lokuzalwa","cash prize":"umklomelo wemali","physical prize":"umklomelo ophathekayo","account":"i-akhawunti","participant":"umbambiqhaza","product":"umkhiqizo","results":"imiphumela","profile":"iphrofayela","verification":"ukuqinisekisa","sponsor":"umxhasi","help":"usizo","Check":"Check"},
    },
    "ps-AF": {
        "language": "natural Afghan Pashto in Arabic script",
        "direction": "rtl", "script": "Arabic",
        "warning": "Use Pashto vocabulary and grammar, not Persian, Dari, or Urdu.",
        "glossary": {"prize":"جایزه","claim":"د جایزې غوښتنه وکړئ","slogan":"شعار","Mystery Prize":"مرموزه جایزه","birthday":"زېږون ورځ","cash prize":"نغدي جایزه","physical prize":"فزیکي جایزه","account":"حساب","participant":"ګډونوال","product":"محصول","results":"پایلې","profile":"پروفایل","verification":"تایید","sponsor":"سپانسر","help":"مرسته","Check":"Check"},
    },
    "arz-EG": {
        "language": "natural Egyptian Arabic",
        "direction": "rtl", "script": "Arabic",
        "warning": "Use clear Egyptian Arabic suitable for a website, not unrelated Modern Standard Arabic and not another regional dialect.",
        "glossary": {"prize":"الجايزة","claim":"اطلب الجايزة","slogan":"الشعار","Mystery Prize":"جايزة غامضة","birthday":"تاريخ الميلاد","cash prize":"جايزة نقدية","physical prize":"جايزة مادية","account":"الحساب","participant":"المشترك","product":"المنتج","results":"النتائج","profile":"الملف الشخصي","verification":"التحقق","sponsor":"الراعي","help":"المساعدة","Check":"Check"},
    },
    "jv-ID": {
        "language": "natural Indonesian Javanese in Latin script",
        "direction": "ltr", "script": "Latin",
        "warning": "Use real Javanese, not Indonesian. Keep a clear, respectful website register.",
        "glossary": {"prize":"hadiah","claim":"jaluk hadiah","slogan":"slogan","Mystery Prize":"hadiah misteri","birthday":"tanggal lair","cash prize":"hadiah awis awujud dhuwit","physical prize":"hadiah fisik","account":"akun","participant":"peserta","product":"produk","results":"asil","profile":"profil","verification":"verifikasi","sponsor":"sponsor","help":"pitulungan","Check":"Check"},
    },
    "apc-Arab": {
        "language": "natural North Levantine Arabic",
        "direction": "rtl", "script": "Arabic",
        "warning": "Use clear North Levantine Arabic suitable for a website, not Egyptian, Gulf, or unrelated formal text.",
        "glossary": {"prize":"الجائزة","claim":"اطلب الجائزة","slogan":"الشعار","Mystery Prize":"جائزة غامضة","birthday":"تاريخ الميلاد","cash prize":"جائزة نقدية","physical prize":"جائزة مادية","account":"الحساب","participant":"المشترك","product":"المنتج","results":"النتائج","profile":"الملف الشخصي","verification":"التحقق","sponsor":"الراعي","help":"المساعدة","Check":"Check"},
    },
    "bho-IN": {
        "language": "natural Bhojpuri in Devanagari script",
        "direction": "ltr", "script": "Devanagari",
        "warning": "Use Bhojpuri grammar and vocabulary, not standard Hindi or another Bihari language.",
        "glossary": {"prize":"इनाम","claim":"दावा करीं","slogan":"नारा","Mystery Prize":"रहस्यमय इनाम","birthday":"जनमदिन","cash prize":"नकद इनाम","physical prize":"भौतिक इनाम","account":"खाता","participant":"प्रतिभागी","product":"उत्पाद","results":"नतीजा","profile":"प्रोफ़ाइल","verification":"सत्यापन","sponsor":"प्रायोजक","help":"मदद","Check":"Check"},
    },
    "ary-MA": {
        "language": "natural Moroccan Darija in Arabic script",
        "direction": "rtl", "script": "Arabic",
        "warning": "Use clear Moroccan Darija in Arabic script, not Egyptian, Algerian, or generic unrelated Arabic.",
        "glossary": {"prize":"الجايزة","claim":"طلب الجايزة","slogan":"الشعار","Mystery Prize":"جايزة غامضة","birthday":"تاريخ الميلاد","cash prize":"جايزة نقدية","physical prize":"جايزة مادية","account":"الحساب","participant":"المشارك","product":"المنتج","results":"النتائج","profile":"الملف الشخصي","verification":"التحقق","sponsor":"الراعي","help":"المساعدة","Check":"Check"},
    },
    "arq-DZ": {
        "language": "natural Algerian Darja in Arabic script",
        "direction": "rtl", "script": "Arabic",
        "warning": "Use clear Algerian Darja in Arabic script, not Moroccan, Egyptian, or generic unrelated Arabic.",
        "glossary": {"prize":"الجايزة","claim":"اطلب الجايزة","slogan":"الشعار","Mystery Prize":"جايزة غامضة","birthday":"تاريخ الميلاد","cash prize":"جايزة نقدية","physical prize":"جايزة مادية","account":"الحساب","participant":"المشارك","product":"المنتج","results":"النتائج","profile":"الملف الشخصي","verification":"التحقق","sponsor":"الراعي","help":"المساعدة","Check":"Check"},
    },
    "su-ID": {
        "language": "natural Indonesian Sundanese in Latin script",
        "direction": "ltr", "script": "Latin",
        "warning": "Use real Sundanese, not Indonesian or Javanese. Keep a clear, respectful website register.",
        "glossary": {"prize":"hadiah","claim":"nyuhunkeun hadiah","slogan":"slogan","Mystery Prize":"hadiah misteri","birthday":"tanggal lahir","cash prize":"hadiah artos kontan","physical prize":"hadiah fisik","account":"akun","participant":"pamilon","product":"produk","results":"hasil","profile":"profil","verification":"verifikasi","sponsor":"sponsor","help":"bantosan","Check":"Check"},
    },
}

PROTECTED_TERMS = sorted([
    "Royal Crown Deluxe", "Slogan Studio", "Jumping Jack", "Pink Dot",
    "Royal Vault", "AFTERTRACE", "FULL CLAIM", "My achievements",
    "WINLUMA", "YouTube", "DOUBLE", "AD50", "W1", "Check",
    "dreams@winluma.com", "sponsors@winluma.com",
], key=len, reverse=True)

URL = r"https?://[^\s)\]>]+"
EMAIL = r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}"
PLACEHOLDER = r"\{[^{}]+\}|%\d*\$?[sdif]|:\w+"
HTML = r"</?[^>]+>|&[A-Za-z0-9#]+;"
FORMULA = r"\d+(?:[.,]\d+)?\s*[×x*]\s*\d+(?:[.,]\d+)?\s*\+\s*\d+(?:[.,]\d+)?\s*=\s*\d+(?:[.,]\d+)?"
DATE = r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?)?"
NUMBER = r"(?:[€$£]\s*)?\d+(?:[.,]\d+)*(?:\s*%|\s*(?:EUR|USD|MiB|KiB))?"
PROTECTED_RE = re.compile(
    "(" + "|".join([URL, EMAIL, PLACEHOLDER, HTML, FORMULA, DATE, NUMBER] + [re.escape(x) for x in PROTECTED_TERMS]) + ")",
    re.IGNORECASE,
)
DIGIT_TRANSLATION = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
ARABIC_RANGES = ((0x0600,0x06FF),(0x0750,0x077F),(0x08A0,0x08FF),(0xFB50,0xFDFF),(0xFE70,0xFEFF))
DEVANAGARI_RANGES = ((0x0900,0x097F),)
GURMUKHI_RANGES = ((0x0A00,0x0A7F),)
CRITICAL_RE = re.compile(
    r"dream|try|mystery|birthday|claim|deadline|reward|achievement|referr|friendship|"
    r"cash prize|physical prize|advertis|W1|AD50|80%|DOUBLE|FULL CLAIM|"
    r"Jumping Jack|Pink Dot|Royal Crown|planned|coming|future|United States|"
    r"age|guardian|free|cost|payment|deliver|ship|consent|YouTube",
    re.IGNORECASE,
)

def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def normalize_digits(value: str) -> str:
    return value.translate(DIGIT_TRANSLATION)

def numeric_signature(value: str) -> Counter[str]:
    return Counter(re.findall(r"\d+(?:[.,]\d+)*", normalize_digits(value)))

def exact_signature(pattern: str, value: str, flags: int = 0) -> Counter[str]:
    return Counter(re.findall(pattern, value, flags))

def technical_errors(source: str, target: str) -> list[str]:
    errors: list[str] = []
    if numeric_signature(source) != numeric_signature(target):
        errors.append("numeric_token_multiset")
    for name, pattern, flags in [
        ("url", URL, 0), ("email", EMAIL, 0), ("placeholder", PLACEHOLDER, 0),
        ("html", HTML, 0), ("formula", FORMULA, 0), ("date", DATE, 0),
    ]:
        if exact_signature(pattern, source, flags) != exact_signature(pattern, target, flags):
            errors.append(name + "_multiset")
    for symbol in ("%", "€", "$", "£"):
        if source.count(symbol) != target.count(symbol):
            errors.append("symbol_count:" + symbol)
    for term in PROTECTED_TERMS:
        if term.lower() in source.lower() and term.lower() not in target.lower():
            errors.append("protected_term:" + term)
    return errors

def count_script(value: str, script: str) -> int:
    if script == "Arabic":
        return sum(any(start <= ord(ch) <= end for start, end in ARABIC_RANGES) for ch in value)
    if script == "Devanagari":
        return sum(any(start <= ord(ch) <= end for start, end in DEVANAGARI_RANGES) for ch in value)
    return sum("LATIN" in unicodedata.name(ch, "") for ch in value)

def count_gurmukhi(value: str) -> int:
    return sum(any(start <= ord(ch) <= end for start, end in GURMUKHI_RANGES) for ch in value)

def pathological_repetition(value: str) -> bool:
    words = re.findall(r"\w+", value.lower(), re.UNICODE)
    if len(words) < 12:
        return False
    for n in (2, 3, 4):
        grams = [tuple(words[i:i+n]) for i in range(len(words)-n+1)]
        if grams and Counter(grams).most_common(1)[0][1] >= 5:
            return True
    return False

def mask_source(source: str, serial: int) -> tuple[str, list[tuple[str, str]]]:
    mapping: list[tuple[str, str]] = []
    def replace(match: re.Match[str]) -> str:
        token = f"⟦WL{serial:05d}_{len(mapping):02d}⟧"
        mapping.append((token, match.group(0)))
        return token
    return PROTECTED_RE.sub(replace, source), mapping

def mask_existing_target(target: str, mapping: list[tuple[str, str]]) -> str:
    value = target
    for token, original in mapping:
        index = value.find(original)
        if index < 0:
            raise ValueError(f"target missing protected original {original!r}")
        value = value[:index] + token + value[index + len(original):]
    return value

def restore_target(target: str, mapping: list[tuple[str, str]]) -> str:
    value = target.strip()
    for token, original in mapping:
        candidates = [token, token.replace("⟦", "[" ).replace("⟧", "]"), token.replace("_", " ")]
        found = next((candidate for candidate in candidates if candidate in value), None)
        if found is None:
            raise ValueError(f"missing protected token {token}")
        value = value.replace(found, original, 1)
    return normalize_digits(value.strip())

def pack_batches(items: list[dict[str, Any]], max_items: int, max_chars: int) -> list[list[dict[str, Any]]]:
    batches: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    chars = 0
    for item in items:
        size = len(item.get("source", "")) + len(item.get("target", ""))
        if current and (len(current) >= max_items or chars + size > max_chars):
            batches.append(current)
            current, chars = [], 0
        current.append(item)
        chars += size
    if current:
        batches.append(current)
    return batches

class QwenClient:
    def __init__(self, locale: str, endpoint: str):
        self.locale = locale
        self.profile = LOCALES[locale]
        self.endpoint = endpoint.rstrip("/") + "/v1/chat/completions"
        self.calls = 0
        self.retries = 0
        self.failures: list[dict[str, Any]] = []

    def system_prompt(self, mode: str) -> str:
        profile = self.profile
        glossary = "; ".join(f"{source} → {target}" for source, target in profile["glossary"].items())
        task = "translate the source text" if mode == "translate" else "review the supplied translation against the source and return a corrected final translation"
        return (
            f"You are the senior WINLUMA translator for {profile['language']} ({self.locale}). "
            f"Your task is to {task}. {profile['warning']} "
            "Translate every clause completely; never summarize, simplify away conditions, invent facts, or copy unrelated corpus text. "
            "Use natural public website language while preserving the page's emotional, practical, promotional, or explanatory purpose. "
            "Preserve every token shaped like ⟦WL...⟧ exactly once and unchanged. These tokens protect names, numbers, formulas, URLs, emails, dates, placeholders, or markup. "
            "Keep present, prototype, approved-planned, coming, and future states distinct. Amsterdam pages remain about Amsterdam. "
            "WINLUMA participation is free; do not imply payment by participants. "
            "For Dreams, preserve the warm meaning of I Have a Dream and TRY as genuine daily effort, not a promise that one dream is completed every day. Several attempts may be in progress. "
            "Reward rules, thresholds, timing, currencies, examples, claim deadlines, W1, AD50, and the around-80% ambition must retain their exact meaning. "
            "Return only JSON, with no markdown or commentary. "
            f"Preferred terminology where context fits: {glossary}."
        )

    def request(self, mode: str, records: list[dict[str, Any]], attempt: int = 0) -> dict[str, str]:
        self.calls += 1
        compact = []
        for record in records:
            row = {"id": record["id"], "source": record["source"]}
            if mode == "review":
                row["current_target"] = record["target"]
            compact.append(row)
        instruction = (
            "Return an object with one property named translations. Its value must be an array with exactly one object per input record, in the same order. "
            "Each object must contain exactly id and target. Copy each id exactly."
        )
        if mode == "review":
            instruction += " Keep a correct current_target unchanged; replace it only where accuracy, completeness, regional language, grammar, or naturalness needs correction."
        body = {
            "model": "qwen",
            "messages": [
                {"role": "system", "content": self.system_prompt(mode)},
                {"role": "user", "content": instruction + "\nINPUT:\n" + json.dumps(compact, ensure_ascii=False)},
            ],
            "temperature": 0,
            "max_tokens": 8192,
            "cache_prompt": True,
        }
        raw_body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(self.endpoint, data=raw_body, headers={"Content-Type":"application/json"})
        try:
            with urllib.request.urlopen(request, timeout=1800) as response:
                payload = json.load(response)
        except Exception as exc:
            if attempt < 3:
                self.retries += 1
                time.sleep(2 ** attempt)
                return self.request(mode, records, attempt + 1)
            raise RuntimeError(f"Qwen request failed: {exc}") from exc
        content = payload["choices"][0]["message"]["content"].strip()
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.IGNORECASE | re.DOTALL).strip()
        try:
            parsed = json.loads(cleaned)
        except Exception as exc:
            if attempt < 2:
                self.retries += 1
                return self.request(mode, records, attempt + 1)
            raise RuntimeError(f"invalid JSON response: {cleaned[:500]}") from exc
        rows = parsed.get("translations") if isinstance(parsed, dict) else parsed
        if not isinstance(rows, list):
            raise RuntimeError("response does not contain a translations array")
        result: dict[str, str] = {}
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"id", "target"}:
                raise RuntimeError("invalid translation row schema")
            if not isinstance(row["id"], str) or not isinstance(row["target"], str):
                raise RuntimeError("invalid translation row types")
            if row["id"] in result:
                raise RuntimeError("duplicate response id")
            result[row["id"]] = row["target"].strip()
        expected = [record["id"] for record in records]
        if set(result) != set(expected):
            raise RuntimeError(f"response id mismatch: expected {expected}, received {sorted(result)}")
        return result

    def translate_with_split(self, mode: str, records: list[dict[str, Any]], depth: int = 0) -> dict[str, str]:
        try:
            return self.request(mode, records)
        except Exception as exc:
            self.failures.append({"mode":mode,"depth":depth,"records":[x["id"] for x in records],"error":str(exc)[:1000]})
            if len(records) == 1:
                raise
            self.retries += 1
            middle = len(records) // 2
            left = self.translate_with_split(mode, records[:middle], depth + 1)
            right = self.translate_with_split(mode, records[middle:], depth + 1)
            return {**left, **right}

def validate_target(locale: str, source: str, target: str, strict_script: bool = True) -> list[str]:
    profile = LOCALES[locale]
    issues = technical_errors(source, target)
    if not target.strip():
        issues.append("empty")
    if len(source) >= 45 and source.casefold() == target.casefold():
        issues.append("untranslated_source_identical")
    if pathological_repetition(target):
        issues.append("pathological_repetition")
    if strict_script and len(re.findall(r"\w", source, re.UNICODE)) >= 4:
        script_count = count_script(target, profile["script"])
        letter_count = sum(ch.isalpha() for ch in target)
        protected_letters = sum(ch.isalpha() for term in PROTECTED_TERMS if term.lower() in target.lower() for ch in term)
        relevant = max(1, letter_count - protected_letters)
        if profile["script"] in {"Arabic", "Devanagari"} and script_count / relevant < 0.42:
            issues.append(f"wrong_or_insufficient_{profile['script']}_script")
        if profile["script"] == "Latin" and script_count / relevant < 0.42:
            issues.append("wrong_or_insufficient_Latin_script")
    if locale == "pnb-Arab-PK" and count_gurmukhi(target):
        issues.append("Gurmukhi_found_in_Shahmukhi_target")
    return sorted(set(issues))

def translate_locale(locale: str, output_root: Path, endpoint: str) -> None:
    if locale not in LOCALES:
        raise SystemExit(f"unsupported locale {locale}")
    started = time.time()
    data = compact_payload()
    fields = data["fields"]
    translatable = [field for field in fields if field["kind"] in {"public_text", "shared_ui"}]
    exact = [field for field in fields if field["kind"] in {"internal_page_target", "link_target"}]
    if len(fields) != 1527 or len(translatable) != 1465 or len(exact) != 62:
        raise RuntimeError("unexpected source contract counts")

    unique: OrderedDict[str, str] = OrderedDict()
    for field in translatable:
        unique.setdefault(field["source_text"], f"U{len(unique)+1:04d}")

    serial_by_id: dict[str, int] = {identifier: index for index, identifier in enumerate(unique.values(), 1)}
    first_records: list[dict[str, Any]] = []
    mappings: dict[str, list[tuple[str, str]]] = {}
    source_by_id: dict[str, str] = {}
    for source, identifier in unique.items():
        masked, mapping = mask_source(source, serial_by_id[identifier])
        mappings[identifier] = mapping
        source_by_id[identifier] = source
        first_records.append({"id":identifier,"source":masked})

    locale_dir = output_root / locale
    locale_dir.mkdir(parents=True, exist_ok=True)
    client = QwenClient(locale, endpoint)
    first_targets: dict[str, str] = {}
    batches = pack_batches(first_records, max_items=22, max_chars=9000)
    for batch_index, batch in enumerate(batches, 1):
        raw = client.translate_with_split("translate", batch)
        for record in batch:
            identifier = record["id"]
            target = restore_target(raw[identifier], mappings[identifier])
            issues = validate_target(locale, source_by_id[identifier], target)
            if issues:
                single = client.translate_with_split("translate", [record])
                target = restore_target(single[identifier], mappings[identifier])
                issues = validate_target(locale, source_by_id[identifier], target)
            if issues:
                raise RuntimeError(f"first-pass validation failed for {identifier}: {issues}")
            first_targets[identifier] = target
        write_json(locale_dir / "checkpoint_first_pass.json", {
            "locale":locale,"completed_batches":batch_index,"total_batches":len(batches),
            "completed_unique_sources":len(first_targets),"calls":client.calls,"retries":client.retries,
            "targets":first_targets,
        })

    review_records: list[dict[str, Any]] = []
    for identifier, source in source_by_id.items():
        masked_source, mapping = mask_source(source, serial_by_id[identifier])
        masked_target = mask_existing_target(first_targets[identifier], mapping)
        review_records.append({"id":identifier,"source":masked_source,"target":masked_target})
        mappings[identifier] = mapping

    final_targets: dict[str, str] = {}
    review_batches = pack_batches(review_records, max_items=14, max_chars=9000)
    changed = 0
    for batch_index, batch in enumerate(review_batches, 1):
        raw = client.translate_with_split("review", batch)
        for record in batch:
            identifier = record["id"]
            target = restore_target(raw[identifier], mappings[identifier])
            issues = validate_target(locale, source_by_id[identifier], target)
            if issues:
                single = client.translate_with_split("review", [record])
                target = restore_target(single[identifier], mappings[identifier])
                issues = validate_target(locale, source_by_id[identifier], target)
            if issues:
                raise RuntimeError(f"review-pass validation failed for {identifier}: {issues}")
            final_targets[identifier] = target
            if target != first_targets[identifier]:
                changed += 1
        write_json(locale_dir / "checkpoint_review_pass.json", {
            "locale":locale,"completed_batches":batch_index,"total_batches":len(review_batches),
            "completed_unique_sources":len(final_targets),"review_changes":changed,
            "calls":client.calls,"retries":client.retries,"targets":final_targets,
        })

    target_by_source = {source: final_targets[identifier] for source, identifier in unique.items()}
    records = []
    validation_issues: list[dict[str, Any]] = []
    for field in fields:
        target = field["source_text"] if field["kind"] in {"internal_page_target", "link_target"} else target_by_source[field["source_text"]]
        record = {
            "field_id":field["field_id"],"page_id":field["page_id"],"kind":field["kind"],
            "source_text":field["source_text"],"source_sha256":field["sha256"],
            "target_text":target,"target_sha256":sha256_text(target),"target_pointer":field.get("target_pointer"),
        }
        records.append(record)
        if sha256_text(field["source_text"]) != field["sha256"]:
            validation_issues.append({"field_id":field["field_id"],"type":"source_hash"})
        if field["kind"] in {"internal_page_target", "link_target"}:
            if target != field["source_text"]:
                validation_issues.append({"field_id":field["field_id"],"type":"exact_target_changed"})
        else:
            issues = validate_target(locale, field["source_text"], target)
            if issues:
                validation_issues.append({"field_id":field["field_id"],"type":"target_contract","issues":issues})

    all_target_text = "\n".join(record["target_text"] for record in records if record["kind"] in {"public_text","shared_ui"})
    script_count = count_script(all_target_text, LOCALES[locale]["script"])
    if LOCALES[locale]["script"] in {"Arabic","Devanagari"} and script_count < 1500:
        validation_issues.append({"type":"aggregate_script_count","count":script_count})
    if locale == "pnb-Arab-PK" and count_gurmukhi(all_target_text):
        validation_issues.append({"type":"aggregate_Gurmukhi_in_Shahmukhi"})

    profile = LOCALES[locale]
    package = {
        "format":"winluma.seo-v4.source-bound-translation.v2",
        "source_revision":"v4","internal_locale_id":locale,"language":profile["language"],
        "direction":profile["direction"],"source_bundle_sha256":data["source_bundle_sha256"],
        "source_contract_sha256":data["compact_payload_sha256"],
        "model":{"name":"Qwen/Qwen3-4B-Instruct-2507","quantization":"Q4_K_M","license":"Apache-2.0"},
        "method":{"first_pass":"Qwen locale-specific complete translation","second_pass":"Qwen source-target linguistic and semantic review","protected_token_masking":True},
        "review_level":"two-pass AI linguistic review","native_human_review":False,
        "counts":{"fields":1527,"translated_fields":1465,"exact_route_link_fields":62,"unique_source_texts":len(unique),"review_changed_unique_targets":changed},
        "records":records,
        "remaining":["qualified native-human linguistic and dialect review","native-market SEO keyword research","rendered RTL/layout review","route, canonical and hreflang verification","application integration, staging and publication approval"],
    }
    validation = {
        "result":"PASS" if not validation_issues else "FAIL","locale":locale,
        "expected_fields":1527,"actual_fields":len(records),"translated_fields":1465,"exact_fields":62,
        "source_binding_preserved":not any(issue.get("type")=="source_hash" for issue in validation_issues),
        "script":profile["script"],"script_character_count":script_count,
        "issue_count":len(validation_issues),"issues":validation_issues,
    }
    if validation["result"] != "PASS":
        write_json(locale_dir / "validation_failed.json", validation)
        raise RuntimeError(json.dumps(validation, ensure_ascii=False)[:20000])

    critical = [record for record in records if record["kind"] in {"public_text","shared_ui"} and CRITICAL_RE.search(record["source_text"])]
    random.seed(20261205 + list(LOCALES).index(locale))
    ordinary = [record for record in records if record["kind"] in {"public_text","shared_ui"} and record not in critical]
    sample = critical[:80] + random.sample(ordinary, min(40, len(ordinary)))
    audit = {
        "locale":locale,"language":profile["language"],"model":package["model"],
        "two_pass_review":True,"unique_sources":len(unique),"review_changed_unique_targets":changed,
        "api_calls":client.calls,"automatic_retries":client.retries,"split_failures":client.failures,
        "semantic_sample_count":len(sample),
        "sample":[{"field_id":record["field_id"],"source":record["source_text"],"target":record["target_text"]} for record in sample],
        "native_human_certification":False,"elapsed_seconds":round(time.time()-started,2),
    }
    write_json(locale_dir / "translation.json", package)
    write_json(locale_dir / "validation.json", validation)
    write_json(locale_dir / "ai_review.json", audit)
    (locale_dir / "README.txt").write_text(
        f"{locale} — {profile['language']}\n1,527 source-bound fields: 1,465 translated and 62 preserved exactly.\n"
        "Two-pass AI translation and review completed. Native-human certification and rendered integration review remain pending.\n",
        encoding="utf-8",
    )
    locale_zip = output_root / f"WINLUMA_SEO_v4_{locale}_BATCH09_AI_REVIEWED.zip"
    with zipfile.ZipFile(locale_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(locale_dir.rglob("*")):
            if path.is_file() and not path.name.startswith("checkpoint_"):
                archive.write(path, arcname=f"{locale}/{path.relative_to(locale_dir).as_posix()}")
    with zipfile.ZipFile(locale_zip) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("locale ZIP CRC failure")
        for name in archive.namelist():
            if name.endswith(".json"):
                json.loads(archive.read(name))
    print(json.dumps({"result":"PASS","locale":locale,"fields":1527,"review_changes":changed,"calls":client.calls,"elapsed_seconds":audit["elapsed_seconds"],"zip":str(locale_zip)}, ensure_ascii=False), flush=True)

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--locale", required=True, choices=list(LOCALES))
    parser.add_argument("--output-root", default="batch09-output")
    parser.add_argument("--endpoint", default=os.environ.get("QWEN_ENDPOINT", "http://127.0.0.1:8080"))
    args = parser.parse_args()
    translate_locale(args.locale, Path(args.output_root), args.endpoint)

if __name__ == "__main__":
    main()
