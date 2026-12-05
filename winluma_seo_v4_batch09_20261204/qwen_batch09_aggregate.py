#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import stat
import zipfile
from pathlib import Path, PurePosixPath

from batch09_runner import compact_payload
from qwen_batch09_worker import LOCALES, sha256_text, validate_target


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def only(root: Path, pattern: str) -> Path:
    found = [path for path in root.rglob(pattern) if path.is_file()]
    if len(found) != 1:
        raise RuntimeError(f"Expected exactly one {pattern}, found {len(found)}")
    return found[0]


def safe_member(name: str) -> bool:
    path = PurePosixPath(name)
    return bool(name) and not path.is_absolute() and ".." not in path.parts and "\\" not in name


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-root", required=True)
    parser.add_argument("--output-root", required=True)
    args = parser.parse_args()
    input_root = Path(args.input_root)
    output_root = Path(args.output_root)
    output_root.mkdir(parents=True, exist_ok=True)
    data = compact_payload()
    source_fields = data["fields"]
    source_ids = [field["field_id"] for field in source_fields]

    stage_name = "WINLUMA_SEO_v4_TRANSLATIONS_BATCH09_LANGUAGES_81_TO_90"
    stage = output_root / stage_name
    shutil.rmtree(stage, ignore_errors=True)
    for directory in ("translations", "validation", "ai_review", "per_language", "source_contract", "handover"):
        (stage / directory).mkdir(parents=True, exist_ok=True)

    locale_reports = []
    all_issues = []
    total_fields = 0
    total_review_changes = 0
    for locale, profile in LOCALES.items():
        translation_path = only(input_root, f"{locale}/translation.json")
        validation_path = only(input_root, f"{locale}/validation.json")
        review_path = only(input_root, f"{locale}/ai_review.json")
        readme_path = only(input_root, f"{locale}/README.txt")
        locale_zip_path = only(input_root, f"WINLUMA_SEO_v4_{locale}_BATCH09_AI_REVIEWED.zip")

        package = json.loads(translation_path.read_text(encoding="utf-8"))
        validation = json.loads(validation_path.read_text(encoding="utf-8"))
        audit = json.loads(review_path.read_text(encoding="utf-8"))
        if validation.get("result") != "PASS":
            all_issues.append({"locale":locale,"type":"locale_validation_not_pass"})
        if package.get("internal_locale_id") != locale:
            all_issues.append({"locale":locale,"type":"locale_identity"})
        if package.get("source_bundle_sha256") != data["source_bundle_sha256"]:
            all_issues.append({"locale":locale,"type":"source_bundle_binding"})
        records = package.get("records")
        if not isinstance(records, list) or len(records) != 1527:
            all_issues.append({"locale":locale,"type":"field_count","actual":len(records) if isinstance(records,list) else None})
            continue
        if [record.get("field_id") for record in records] != source_ids:
            all_issues.append({"locale":locale,"type":"field_identity_or_order"})
        for source, record in zip(source_fields, records):
            if record.get("source_text") != source["source_text"] or record.get("source_sha256") != source["sha256"]:
                all_issues.append({"locale":locale,"field_id":source["field_id"],"type":"source_binding"})
                continue
            target = record.get("target_text")
            if not isinstance(target, str) or not target.strip():
                all_issues.append({"locale":locale,"field_id":source["field_id"],"type":"empty_target"})
                continue
            if record.get("target_sha256") != sha256_text(target):
                all_issues.append({"locale":locale,"field_id":source["field_id"],"type":"target_hash"})
            if source["kind"] in {"internal_page_target","link_target"}:
                if target != source["source_text"]:
                    all_issues.append({"locale":locale,"field_id":source["field_id"],"type":"exact_target_changed"})
            else:
                issues = validate_target(locale, source["source_text"], target)
                if issues:
                    all_issues.append({"locale":locale,"field_id":source["field_id"],"type":"target_contract","issues":issues})
        with zipfile.ZipFile(locale_zip_path) as locale_zip:
            bad = locale_zip.testzip()
            if bad:
                all_issues.append({"locale":locale,"type":"locale_zip_crc","member":bad})
            for name in locale_zip.namelist():
                if not safe_member(name):
                    all_issues.append({"locale":locale,"type":"locale_zip_unsafe_path","member":name})
                if name.endswith(".json"):
                    json.loads(locale_zip.read(name))
        shutil.copy2(translation_path, stage / "translations" / f"{locale}.json")
        shutil.copy2(validation_path, stage / "validation" / f"{locale}.json")
        shutil.copy2(review_path, stage / "ai_review" / f"{locale}.json")
        shutil.copy2(readme_path, stage / "handover" / f"{locale}_README.txt")
        shutil.copy2(locale_zip_path, stage / "per_language" / locale_zip_path.name)
        total_fields += len(records)
        changes = int(package.get("counts",{}).get("review_changed_unique_targets",0))
        total_review_changes += changes
        locale_reports.append({
            "position": 81 + list(LOCALES).index(locale),
            "locale":locale,"language":profile["language"],"direction":profile["direction"],
            "fields":len(records),"translated_fields":1465,"exact_fields":62,
            "unique_source_texts":package.get("counts",{}).get("unique_source_texts"),
            "review_changed_unique_targets":changes,
            "api_calls":audit.get("api_calls"),"automatic_retries":audit.get("automatic_retries"),
            "semantic_sample_count":audit.get("semantic_sample_count"),
            "validation":"PASS","native_human_review":False,
        })

    if total_fields != 15270:
        all_issues.append({"type":"batch_target_count","expected":15270,"actual":total_fields})
    if len(locale_reports) != 10:
        all_issues.append({"type":"locale_count","expected":10,"actual":len(locale_reports)})
    if all_issues:
        write_json(output_root / "BATCH09_AGGREGATION_FAILED.json", {"result":"FAIL","issues":all_issues})
        raise RuntimeError(json.dumps(all_issues[:30], ensure_ascii=False))

    write_json(stage / "source_contract" / "English_Source_Manifest_v4_compact_verified.json", data)
    report = {
        "format":"winluma.seo-v4.batch09.final-report.v1",
        "batch":9,"locale_positions":"81-90","language_count":10,
        "fields_per_language":1527,"translated_fields_per_language":1465,"exact_fields_per_language":62,
        "total_target_fields":15270,"source_page_count":43,
        "source_bundle_sha256":data["source_bundle_sha256"],"source_contract_sha256":data["compact_payload_sha256"],
        "translation_model":{"name":"Qwen/Qwen3-4B-Instruct-2507","quantization":"Q4_K_M","license":"Apache-2.0"},
        "method":"Complete first-pass translation followed by complete source-target second-pass AI review, exact-token masking, locale terminology guidance, structural validation and ZIP read-back.",
        "review_changed_unique_targets_total":total_review_changes,
        "status":"AI_TRANSLATION_AND_REVIEW_COMPLETE_PENDING_NATIVE_HUMAN_REVIEW_AND_INTEGRATION",
        "native_human_certification":False,
        "locales":locale_reports,
        "remaining_outside_package":[
            "qualified native-human linguistic and dialect review",
            "native-market keyword research and final SEO wording",
            "rendered RTL, wrapping, mobile and accessibility review",
            "route, canonical, public-language and hreflang reconciliation",
            "translation builder integration, staging and production qualification",
        ],
    }
    write_json(stage / "BATCH09_FINAL_REPORT.json", report)
    (stage / "00_READ_ME_FIRST.txt").write_text(
        "WINLUMA SEO v4 — Batch 09, locale positions 81–90\n\n"
        "This package contains ten complete source-bound AI translations of the 43-page v4 English assignment.\n"
        "Each locale contains 1,527 fields: 1,465 translated public/interface fields and 62 exact route/link fields.\n"
        "All source IDs, order, English source text and source hashes are preserved.\n"
        "The work received a full second AI source-target review and technical validation.\n"
        "It is not native-human certification and is not a production installer.\n",
        encoding="utf-8",
    )
    (stage / "IMPORT_SCOPE.txt").write_text(
        "Import only the ten canonical JSON files under translations/.\n"
        "The per_language ZIPs contain copies for separate handoff and must not be imported again.\n"
        "Files under validation/, ai_review/, source_contract/ and handover/ are evidence, not duplicate imports.\n",
        encoding="utf-8",
    )

    manifest_entries = []
    for path in sorted(stage.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS.txt":
            relative = path.relative_to(stage).as_posix()
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            manifest_entries.append((digest, relative))
    (stage / "SHA256SUMS.txt").write_text("\n".join(f"{digest}  {name}" for digest,name in manifest_entries) + "\n", encoding="utf-8")

    final_zip = output_root / "WINLUMA_SEO_v4_TRANSLATIONS_BATCH09_LANGUAGES_81_TO_90.zip"
    with zipfile.ZipFile(final_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                archive.write(path, arcname=f"{stage.name}/{path.relative_to(stage).as_posix()}")

    zip_issues = []
    with zipfile.ZipFile(final_zip) as archive:
        names = archive.namelist()
        bad = archive.testzip()
        if bad:
            zip_issues.append({"type":"crc","member":bad})
        if len(names) != len(set(names)):
            zip_issues.append({"type":"duplicate_member"})
        for info in archive.infolist():
            if not safe_member(info.filename):
                zip_issues.append({"type":"unsafe_path","member":info.filename})
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                zip_issues.append({"type":"symlink","member":info.filename})
            if info.filename.endswith(".json"):
                json.loads(archive.read(info.filename))
        manifest = archive.read(f"{stage.name}/SHA256SUMS.txt").decode("utf-8")
        manifest_mismatches = []
        for line in manifest.splitlines():
            digest, relative = line.split("  ", 1)
            actual = hashlib.sha256(archive.read(f"{stage.name}/{relative}")).hexdigest()
            if digest != actual:
                manifest_mismatches.append(relative)
        if manifest_mismatches:
            zip_issues.append({"type":"manifest_mismatch","members":manifest_mismatches})
    if zip_issues:
        raise RuntimeError(json.dumps(zip_issues, ensure_ascii=False))

    archive_sha = hashlib.sha256(final_zip.read_bytes()).hexdigest()
    verification = {
        "result":"PASS","archive":final_zip.name,"archive_size_bytes":final_zip.stat().st_size,
        "archive_sha256":archive_sha,"zip_members":len(names),"zip_crc":"PASS",
        "duplicate_members":0,"unsafe_paths":0,"symbolic_links":0,
        "manifest_entries":len(manifest_entries),"manifest_mismatches":0,
        "json_readback":"PASS","languages":10,"fields_per_language":1527,"total_target_fields":15270,
        "source_bindings":"PASS","locale_validators":"PASS",
    }
    write_json(output_root / "WINLUMA_SEO_v4_TRANSLATIONS_BATCH09_INDEPENDENT_VERIFICATION.json", verification)
    (output_root / (final_zip.name + ".sha256.txt")).write_text(f"{archive_sha}  {final_zip.name}\n", encoding="utf-8")
    print(json.dumps(verification, ensure_ascii=False), flush=True)

if __name__ == "__main__":
    main()
