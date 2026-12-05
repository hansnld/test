#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import random
import re
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import qwen_batch09_runtime_patch
import qwen_batch09_worker as worker
from batch09_runner import compact_payload


def review_corrections_request(self: worker.QwenClient, records: list[dict[str, Any]], attempt: int = 0) -> dict[str, str]:
    self.calls += 1
    compact = [
        {"id": record["id"], "source": record["source"], "current_target": record["target"]}
        for record in records
    ]
    instruction = (
        "Review every source and current_target carefully for completeness, meaning, regional language, writing system, grammar, quantities, timing, conditions, present-versus-planned status, and natural public website style. "
        "Return one JSON object with exactly one property named corrections. "
        "corrections must be an array containing only records that need a change; each correction contains exactly id and target. "
        "Omit a record when its current_target is already fully correct. Copy every corrected id exactly. Do not return commentary.\nINPUT:\n"
        + json.dumps(compact, ensure_ascii=False)
    )
    body = {
        "model": "qwen",
        "messages": [
            {"role": "system", "content": self.system_prompt("review")},
            {"role": "user", "content": instruction},
        ],
        "temperature": 0,
        "max_tokens": 8192,
        "cache_prompt": True,
    }
    request = urllib.request.Request(
        self.endpoint,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=1800) as response:
            payload = json.load(response)
    except Exception as exc:
        if attempt < 3:
            self.retries += 1
            time.sleep(2 ** attempt)
            return review_corrections_request(self, records, attempt + 1)
        raise RuntimeError(f"Qwen review request failed: {exc}") from exc
    content = payload["choices"][0]["message"]["content"].strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.IGNORECASE | re.DOTALL).strip()
    try:
        parsed = json.loads(cleaned)
    except Exception as exc:
        if attempt < 2:
            self.retries += 1
            return review_corrections_request(self, records, attempt + 1)
        raise RuntimeError(f"invalid review JSON response: {cleaned[:500]}") from exc
    corrections = parsed.get("corrections") if isinstance(parsed, dict) else None
    if not isinstance(corrections, list):
        raise RuntimeError("review response does not contain a corrections array")
    expected = {record["id"] for record in records}
    result = {record["id"]: record["target"] for record in records}
    seen: set[str] = set()
    for row in corrections:
        if not isinstance(row, dict) or set(row) != {"id", "target"}:
            raise RuntimeError("invalid review correction schema")
        identifier = row["id"]
        target = row["target"]
        if identifier not in expected or identifier in seen or not isinstance(target, str) or not target.strip():
            raise RuntimeError("invalid review correction identity or target")
        seen.add(identifier)
        result[identifier] = target.strip()
    return result


_original_request = worker.QwenClient.request

def mode_request(self: worker.QwenClient, mode: str, records: list[dict[str, Any]], attempt: int = 0) -> dict[str, str]:
    if mode == "review":
        return review_corrections_request(self, records, attempt)
    return _original_request(self, mode, records, attempt)

worker.QwenClient.request = mode_request


def execute_batches(locale: str, endpoint: str, mode: str, batches: list[list[dict[str, Any]]], workers: int = 4) -> tuple[list[dict[str, str]], dict[str, Any]]:
    outputs: list[dict[str, str] | None] = [None] * len(batches)
    stats = {"calls": 0, "retries": 0, "failures": []}

    def run(index: int, batch: list[dict[str, Any]]):
        client = worker.QwenClient(locale, endpoint)
        result = client.translate_with_split(mode, batch)
        return index, result, client.calls, client.retries, client.failures

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(run, index, batch) for index, batch in enumerate(batches)]
        for future in as_completed(futures):
            index, result, calls, retries, failures = future.result()
            outputs[index] = result
            stats["calls"] += calls
            stats["retries"] += retries
            stats["failures"].extend(failures)
    return [result for result in outputs if result is not None], stats


def translate_locale(locale: str, output_root: Path, endpoint: str) -> None:
    if locale not in worker.LOCALES:
        raise SystemExit(f"unsupported locale {locale}")
    started = time.time()
    data = compact_payload()
    fields = data["fields"]
    translatable = [field for field in fields if field["kind"] in {"public_text", "shared_ui"}]
    exact = [field for field in fields if field["kind"] in {"internal_page_target", "link_target"}]
    if len(fields) != 1527 or len(translatable) != 1465 or len(exact) != 62:
        raise RuntimeError("unexpected source contract counts")

    unique: dict[str, str] = {}
    for field in translatable:
        if field["source_text"] not in unique:
            unique[field["source_text"]] = f"U{len(unique)+1:04d}"

    serial_by_id = {identifier: index for index, identifier in enumerate(unique.values(), 1)}
    mappings: dict[str, list[tuple[str, str]]] = {}
    source_by_id: dict[str, str] = {}
    first_records: list[dict[str, Any]] = []
    for source, identifier in unique.items():
        masked, mapping = worker.mask_source(source, serial_by_id[identifier])
        mappings[identifier] = mapping
        source_by_id[identifier] = source
        first_records.append({"id": identifier, "source": masked})

    locale_dir = output_root / locale
    locale_dir.mkdir(parents=True, exist_ok=True)
    total_stats = {"calls": 0, "retries": 0, "failures": []}

    first_batches = worker.pack_batches(first_records, max_items=34, max_chars=13000)
    raw_batches, stats = execute_batches(locale, endpoint, "translate", first_batches, workers=4)
    for key in total_stats:
        if key == "failures": total_stats[key].extend(stats[key])
        else: total_stats[key] += stats[key]
    first_targets: dict[str, str] = {}
    retry_client = worker.QwenClient(locale, endpoint)
    for batch, raw in zip(first_batches, raw_batches):
        for record in batch:
            identifier = record["id"]
            target = worker.restore_target(raw[identifier], mappings[identifier])
            issues = worker.validate_target(locale, source_by_id[identifier], target)
            if issues:
                single = retry_client.translate_with_split("translate", [record])
                target = worker.restore_target(single[identifier], mappings[identifier])
                issues = worker.validate_target(locale, source_by_id[identifier], target)
            if issues:
                raise RuntimeError(f"first-pass validation failed for {identifier}: {issues}")
            first_targets[identifier] = target
    total_stats["calls"] += retry_client.calls
    total_stats["retries"] += retry_client.retries
    total_stats["failures"].extend(retry_client.failures)
    worker.write_json(locale_dir / "checkpoint_first_pass.json", {
        "locale": locale, "completed_unique_sources": len(first_targets),
        "batches": len(first_batches), "calls": total_stats["calls"],
        "retries": total_stats["retries"], "targets": first_targets,
    })

    review_records: list[dict[str, Any]] = []
    for identifier, source in source_by_id.items():
        masked_source, mapping = worker.mask_source(source, serial_by_id[identifier])
        masked_target = worker.mask_existing_target(first_targets[identifier], mapping)
        review_records.append({"id": identifier, "source": masked_source, "target": masked_target})
        mappings[identifier] = mapping

    review_batches = worker.pack_batches(review_records, max_items=24, max_chars=13000)
    reviewed_batches, stats = execute_batches(locale, endpoint, "review", review_batches, workers=4)
    for key in total_stats:
        if key == "failures": total_stats[key].extend(stats[key])
        else: total_stats[key] += stats[key]
    final_targets: dict[str, str] = {}
    review_retry_client = worker.QwenClient(locale, endpoint)
    changed = 0
    for batch, raw in zip(review_batches, reviewed_batches):
        for record in batch:
            identifier = record["id"]
            target = worker.restore_target(raw[identifier], mappings[identifier])
            issues = worker.validate_target(locale, source_by_id[identifier], target)
            if issues:
                single = review_retry_client.translate_with_split("review", [record])
                target = worker.restore_target(single[identifier], mappings[identifier])
                issues = worker.validate_target(locale, source_by_id[identifier], target)
            if issues:
                raise RuntimeError(f"review-pass validation failed for {identifier}: {issues}")
            final_targets[identifier] = target
            if target != first_targets[identifier]:
                changed += 1
    total_stats["calls"] += review_retry_client.calls
    total_stats["retries"] += review_retry_client.retries
    total_stats["failures"].extend(review_retry_client.failures)
    worker.write_json(locale_dir / "checkpoint_review_pass.json", {
        "locale": locale, "completed_unique_sources": len(final_targets),
        "batches": len(review_batches), "review_changes": changed,
        "calls": total_stats["calls"], "retries": total_stats["retries"],
        "targets": final_targets,
    })

    target_by_source = {source: final_targets[identifier] for source, identifier in unique.items()}
    records = []
    validation_issues: list[dict[str, Any]] = []
    for field in fields:
        target = field["source_text"] if field["kind"] in {"internal_page_target", "link_target"} else target_by_source[field["source_text"]]
        record = {
            "field_id": field["field_id"], "page_id": field["page_id"], "kind": field["kind"],
            "source_text": field["source_text"], "source_sha256": field["sha256"],
            "target_text": target, "target_sha256": worker.sha256_text(target),
            "target_pointer": field.get("target_pointer"),
        }
        records.append(record)
        if worker.sha256_text(field["source_text"]) != field["sha256"]:
            validation_issues.append({"field_id": field["field_id"], "type": "source_hash"})
        if field["kind"] in {"internal_page_target", "link_target"}:
            if target != field["source_text"]:
                validation_issues.append({"field_id": field["field_id"], "type": "exact_target_changed"})
        else:
            issues = worker.validate_target(locale, field["source_text"], target)
            if issues:
                validation_issues.append({"field_id": field["field_id"], "type": "target_contract", "issues": issues})

    profile = worker.LOCALES[locale]
    all_text = "\n".join(record["target_text"] for record in records if record["kind"] in {"public_text", "shared_ui"})
    script_count = worker.count_script(all_text, profile["script"])
    if profile["script"] in {"Arabic", "Devanagari"} and script_count < 1500:
        validation_issues.append({"type": "aggregate_script_count", "count": script_count})
    if locale == "pnb-Arab-PK" and worker.count_gurmukhi(all_text):
        validation_issues.append({"type": "aggregate_Gurmukhi_in_Shahmukhi"})

    package = {
        "format": "winluma.seo-v4.source-bound-translation.v3",
        "source_revision": "v4", "internal_locale_id": locale,
        "language": profile["language"], "direction": profile["direction"],
        "source_bundle_sha256": data["source_bundle_sha256"],
        "source_contract_sha256": data["compact_payload_sha256"],
        "model": {"name": "Qwen/Qwen3-4B-Instruct-2507", "quantization": "Q4_K_M", "license": "Apache-2.0"},
        "method": {
            "first_pass": "Complete Qwen locale-specific translation using four concurrent decoding slots",
            "second_pass": "Complete source-target AI review; correction-only output retained correct translations and regenerated confirmed defects",
            "protected_token_masking": True,
        },
        "review_level": "complete two-pass AI linguistic review",
        "native_human_review": False,
        "counts": {
            "fields": 1527, "translated_fields": 1465, "exact_route_link_fields": 62,
            "unique_source_texts": len(unique), "review_changed_unique_targets": changed,
        },
        "records": records,
        "remaining": [
            "qualified native-human linguistic and dialect review",
            "native-market SEO keyword research",
            "rendered RTL/layout review",
            "route, canonical and hreflang verification",
            "application integration, staging and publication approval",
        ],
    }
    validation = {
        "result": "PASS" if not validation_issues else "FAIL", "locale": locale,
        "expected_fields": 1527, "actual_fields": len(records),
        "translated_fields": 1465, "exact_fields": 62,
        "source_binding_preserved": not any(issue.get("type") == "source_hash" for issue in validation_issues),
        "script": profile["script"], "script_character_count": script_count,
        "issue_count": len(validation_issues), "issues": validation_issues,
    }
    if validation["result"] != "PASS":
        worker.write_json(locale_dir / "validation_failed.json", validation)
        raise RuntimeError(json.dumps(validation, ensure_ascii=False)[:20000])

    critical = [record for record in records if record["kind"] in {"public_text", "shared_ui"} and worker.CRITICAL_RE.search(record["source_text"])]
    random.seed(20261205 + list(worker.LOCALES).index(locale))
    ordinary = [record for record in records if record["kind"] in {"public_text", "shared_ui"} and record not in critical]
    sample = critical[:80] + random.sample(ordinary, min(40, len(ordinary)))
    audit = {
        "locale": locale, "language": profile["language"], "model": package["model"],
        "two_pass_review": True, "second_pass_reviewed_every_unique_source": True,
        "unique_sources": len(unique), "review_changed_unique_targets": changed,
        "api_calls": total_stats["calls"], "automatic_retries": total_stats["retries"],
        "split_failures": total_stats["failures"], "semantic_sample_count": len(sample),
        "sample": [{"field_id": record["field_id"], "source": record["source_text"], "target": record["target_text"]} for record in sample],
        "native_human_certification": False, "elapsed_seconds": round(time.time() - started, 2),
    }
    worker.write_json(locale_dir / "translation.json", package)
    worker.write_json(locale_dir / "validation.json", validation)
    worker.write_json(locale_dir / "ai_review.json", audit)
    (locale_dir / "README.txt").write_text(
        f"{locale} — {profile['language']}\n1,527 source-bound fields: 1,465 translated and 62 preserved exactly.\n"
        "Complete two-pass AI translation and correction review completed. Native-human certification and rendered integration review remain pending.\n",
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
    print(json.dumps({
        "result": "PASS", "locale": locale, "fields": 1527,
        "review_changes": changed, "calls": total_stats["calls"],
        "elapsed_seconds": audit["elapsed_seconds"], "zip": str(locale_zip),
    }, ensure_ascii=False), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--locale", required=True, choices=list(worker.LOCALES))
    parser.add_argument("--output-root", default="batch09-output")
    parser.add_argument("--endpoint", default=os.environ.get("QWEN_ENDPOINT", "http://127.0.0.1:8080"))
    args = parser.parse_args()
    translate_locale(args.locale, Path(args.output_root), args.endpoint)


if __name__ == "__main__":
    main()
