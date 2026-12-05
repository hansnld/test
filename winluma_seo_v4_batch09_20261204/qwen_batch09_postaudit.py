#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import re
import stat
import zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

from qwen_batch09_worker import LOCALES, PROTECTED_TERMS, count_gurmukhi, count_script

STAGE_NAME = "WINLUMA_SEO_v4_TRANSLATIONS_BATCH09_LANGUAGES_81_TO_90"
FINAL_NAME = "WINLUMA_SEO_v4_TRANSLATIONS_BATCH09_LANGUAGES_81_TO_90.zip"


def write_json(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def safe_member(name: str) -> bool:
    path = PurePosixPath(name)
    return bool(name) and not path.is_absolute() and ".." not in path.parts and "\\" not in name


def strip_protected(value: str) -> str:
    result = value
    for term in PROTECTED_TERMS:
        result = result.replace(term, " ")
    result = re.sub(r"https?://\S+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", " ", result)
    return result


def run_post_audit(output_root: Path) -> dict:
    stage = output_root / STAGE_NAME
    severe = []
    alerts = []
    translations = {}
    target_occurrences = defaultdict(list)
    source_targets = defaultdict(list)

    for locale, profile in LOCALES.items():
        path = stage / "translations" / f"{locale}.json"
        package = json.loads(path.read_text(encoding="utf-8"))
        records = package["records"]
        translations[locale] = records
        distinct_source_by_target = defaultdict(set)
        for record in records:
            if record["kind"] not in {"public_text", "shared_ui"}:
                continue
            source = record["source_text"]
            target = record["target_text"]
            distinct_source_by_target[target].add(source)
            target_occurrences[target].append((locale, record["field_id"], source))
            source_targets[source].append((locale, target, record["field_id"]))
            if len(source) >= 120:
                ratio = len(target) / max(1, len(source))
                if ratio < 0.22:
                    severe.append({"locale":locale,"field_id":record["field_id"],"type":"severe_truncation_ratio","ratio":round(ratio,3)})
                elif ratio > 4.5:
                    severe.append({"locale":locale,"field_id":record["field_id"],"type":"severe_expansion_ratio","ratio":round(ratio,3)})
                elif ratio < 0.34 or ratio > 3.2:
                    alerts.append({"locale":locale,"field_id":record["field_id"],"type":"unusual_length_ratio","ratio":round(ratio,3)})
            cleaned = strip_protected(target)
            if profile["script"] in {"Arabic", "Devanagari"}:
                english_spans = re.findall(r"\b[A-Za-z]{2,}(?:\s+[A-Za-z]{2,}){5,}\b", cleaned)
                if english_spans:
                    severe.append({"locale":locale,"field_id":record["field_id"],"type":"long_English_residue","sample":english_spans[0][:180]})
            if locale == "pnb-Arab-PK" and count_gurmukhi(target):
                severe.append({"locale":locale,"field_id":record["field_id"],"type":"Gurmukhi_leakage"})
            if profile["script"] == "Latin":
                foreign = count_script(cleaned, "Arabic") + count_script(cleaned, "Devanagari")
                if foreign >= 5:
                    severe.append({"locale":locale,"field_id":record["field_id"],"type":"wrong_script_leakage","characters":foreign})
        for target, sources in distinct_source_by_target.items():
            if len(target) >= 25 and len(sources) >= 6:
                severe.append({"locale":locale,"type":"generic_target_reused_for_many_sources","distinct_sources":len(sources),"target":target[:220]})

    for source, rows in source_targets.items():
        by_target = defaultdict(list)
        for locale, target, field_id in rows:
            by_target[target].append((locale, field_id))
        for target, occurrences in by_target.items():
            locales = sorted({locale for locale, _ in occurrences})
            if len(source) >= 45 and len(target) >= 30 and len(locales) >= 4:
                severe.append({"type":"same_long_target_across_unrelated_locales","locales":locales,"source":source[:220],"target":target[:220]})

    corpus_hashes = {}
    for locale, records in translations.items():
        corpus = "\n".join(record["target_text"] for record in records)
        corpus_hashes[locale] = hashlib.sha256(corpus.encode("utf-8")).hexdigest()
    duplicate_hashes = [locales for locales in defaultdict(list).values()]
    reverse = defaultdict(list)
    for locale, digest in corpus_hashes.items():
        reverse[digest].append(locale)
    for digest, locales in reverse.items():
        if len(locales) > 1:
            severe.append({"type":"duplicate_locale_corpus","locales":locales,"sha256":digest})

    result = {
        "result":"PASS" if not severe else "FAIL",
        "scope":{"languages":10,"fields_per_language":1527,"total_fields":15270,"translated_fields_reviewed":14650},
        "checks":[
            "cross-language identical-target fallback",
            "within-locale generic target reuse",
            "severe truncation and expansion",
            "long English residue in non-Latin targets",
            "wrong-script leakage",
            "duplicate complete locale corpora",
        ],
        "severe_issue_count":len(severe),"alert_count":len(alerts),
        "severe_issues":severe,"non_blocking_alerts":alerts,
        "corpus_sha256":corpus_hashes,
        "native_human_certification":False,
    }
    write_json(stage / "validation" / "POST_AGGREGATION_LINGUISTIC_ANOMALY_AUDIT.json", result)
    if severe:
        write_json(output_root / "BATCH09_POST_AUDIT_FAILED.json", result)
        raise RuntimeError(json.dumps(severe[:25], ensure_ascii=False))

    manifest_entries = []
    for path in sorted(stage.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS.txt":
            manifest_entries.append((hashlib.sha256(path.read_bytes()).hexdigest(), path.relative_to(stage).as_posix()))
    (stage / "SHA256SUMS.txt").write_text("\n".join(f"{digest}  {name}" for digest,name in manifest_entries) + "\n", encoding="utf-8")

    final_zip = output_root / FINAL_NAME
    with zipfile.ZipFile(final_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                archive.write(path, arcname=f"{stage.name}/{path.relative_to(stage).as_posix()}")
    with zipfile.ZipFile(final_zip) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError("post-audit ZIP CRC failure: " + bad)
        names = archive.namelist()
        if len(names) != len(set(names)):
            raise RuntimeError("post-audit duplicate ZIP names")
        for info in archive.infolist():
            if not safe_member(info.filename):
                raise RuntimeError("post-audit unsafe path: " + info.filename)
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise RuntimeError("post-audit symlink: " + info.filename)
            if info.filename.endswith(".json"):
                json.loads(archive.read(info.filename))
        manifest = archive.read(f"{stage.name}/SHA256SUMS.txt").decode("utf-8")
        for line in manifest.splitlines():
            digest, relative = line.split("  ", 1)
            if hashlib.sha256(archive.read(f"{stage.name}/{relative}")).hexdigest() != digest:
                raise RuntimeError("post-audit manifest mismatch: " + relative)

    verification_path = output_root / "WINLUMA_SEO_v4_TRANSLATIONS_BATCH09_INDEPENDENT_VERIFICATION.json"
    verification = json.loads(verification_path.read_text(encoding="utf-8"))
    digest = hashlib.sha256(final_zip.read_bytes()).hexdigest()
    verification.update({
        "archive_size_bytes":final_zip.stat().st_size,"archive_sha256":digest,
        "zip_members":len(names),"manifest_entries":len(manifest_entries),
        "post_aggregation_linguistic_anomaly_audit":"PASS",
        "post_aggregation_non_blocking_alerts":len(alerts),
    })
    write_json(verification_path, verification)
    (output_root / (FINAL_NAME + ".sha256.txt")).write_text(f"{digest}  {FINAL_NAME}\n", encoding="utf-8")
    return result
