#!/usr/bin/env python3
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import sys
from pathlib import Path

import common

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parent
sys.path.insert(0, str(REPO_ROOT / "winluma_seo_v4_batch09_20261204"))
from batch09_runner import compact_payload as old_compact_payload

EXPECTED_METADATA_BASE64_SHA256 = "5fb1e43c3d912eb9cfab6a781d5f281f519894932adba70182c096c42bfb7356"
EXPECTED_METADATA_RAW_SHA256 = "a2dcfe76e171fa0e5e45bf6435615d107491fb2c264198877758ebf767b9d583"


def _metadata() -> dict:
    encoded = (ROOT / "metadata.b64").read_text(encoding="ascii").strip()
    if hashlib.sha256(encoded.encode("ascii")).hexdigest() != EXPECTED_METADATA_BASE64_SHA256:
        raise RuntimeError("Promo17 metadata base64 SHA-256 mismatch")
    raw = gzip.decompress(base64.b64decode(encoded, validate=True))
    if hashlib.sha256(raw).hexdigest() != EXPECTED_METADATA_RAW_SHA256:
        raise RuntimeError("Promo17 metadata JSON SHA-256 mismatch")
    return json.loads(raw.decode("utf-8"))


def load_payload() -> dict:
    base = old_compact_payload()
    metadata = _metadata()
    patch = json.loads((ROOT / "source_patch.json").read_text(encoding="utf-8"))
    page_ids = metadata["page_ids"]
    allowed = set(page_ids)
    patches = {row["field_id"]: row for row in patch["patches"]}

    rows = []
    for field in base["fields"]:
        if field["page_id"] != "_shared" and field["page_id"] not in allowed:
            continue
        field_id = field["field_id"]
        kind = field["kind"]
        source_text = field["source_text"]
        if field_id in patches:
            kind = patches[field_id]["new_kind"]
            source_text = patches[field_id]["new_source"]
        rows.append([field_id, kind, source_text, metadata["pointers"][field_id]])

    canonical = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    actual_contract = hashlib.sha256(canonical).hexdigest()
    if actual_contract != patch["current_field_contract_sha256"]:
        raise RuntimeError(f"Promo17 field-contract SHA-256 mismatch: {actual_contract}")

    fields = []
    pointers = {}
    for field_id, kind, source_text, pointer in rows:
        page_id = "_shared" if field_id.startswith("v4.shared.") else field_id.split(".", 2)[1]
        fields.append(
            {
                "field_id": field_id,
                "page_id": page_id,
                "kind": kind,
                "source_text": source_text,
                "sha256": common.sha256_text(source_text),
                "character_count": len(source_text),
            }
        )
        pointers[field_id] = pointer

    if len(fields) != 537:
        raise RuntimeError(f"Expected 537 Promo17 fields, found {len(fields)}")
    if sum(f["kind"] in {"public_text", "shared_ui"} for f in fields) != 517:
        raise RuntimeError("Unexpected translatable-field count")
    if sum(f["kind"] in {"internal_page_target", "link_target"} for f in fields) != 20:
        raise RuntimeError("Unexpected protected-field count")

    return {
        "format": "winluma.promo17.compact-payload.v1",
        "source_package_sha256": patch["current_source_package_sha256"],
        "structure": metadata["structure_skeleton"],
        "reference": {
            "source_revision": patch["current_source_revision"],
            "source_bundle_sha256": patch["current_source_bundle_sha256"],
            "source_manifest_sha256": patch["current_source_manifest_sha256"],
            "page_ids": page_ids,
            "fields": fields,
        },
        "registry": metadata["registry"],
        "pointers": pointers,
        "partial_targets": {},
        "completed_locales": metadata["completed_locales"],
    }
