#!/usr/bin/env python3
from __future__ import annotations

import base64
import bz2
import hashlib
import json
import os
import sys
from pathlib import Path

import batch09_translate as build

HERE = Path(__file__).resolve().parent
EXPECTED_COMPACT_SHA256 = "6d9956c1817f1e9f290d0d316928699f41392a046bc909be92bb6d35268edb95"
EXPECTED_SOURCE_BUNDLE_SHA256 = "dd7735a2ae0a6bacab8c29731b7c099c3dd5354c2ebb7e140a1d9a1ac73343e5"
EXPECTED_FIELDS = 1527


def compact_payload() -> dict:
    parts = sorted(HERE.glob("payload.part*.b64"))
    if len(parts) != 10:
        raise RuntimeError(f"Expected 10 payload parts, found {len(parts)}")
    encoded = "".join(path.read_text(encoding="utf-8").strip() for path in parts)
    raw = bz2.decompress(base64.b64decode(encoded))
    actual = hashlib.sha256(raw).hexdigest()
    if actual != EXPECTED_COMPACT_SHA256:
        raise RuntimeError(f"Compact payload SHA-256 mismatch: {actual}")
    compact = json.loads(raw.decode("utf-8"))
    if compact.get("s") != EXPECTED_SOURCE_BUNDLE_SHA256:
        raise RuntimeError("Source bundle binding mismatch")
    rows = compact.get("f")
    if not isinstance(rows, list) or len(rows) != EXPECTED_FIELDS:
        raise RuntimeError(f"Expected {EXPECTED_FIELDS} fields, found {len(rows) if isinstance(rows, list) else 'invalid'}")
    fields = []
    for row in rows:
        if not isinstance(row, list) or len(row) != 4:
            raise RuntimeError("Invalid compact field row")
        field_id, kind, source_text, target_pointer = row
        page_id = "_shared" if field_id.startswith("v4.shared.") else field_id.split(".", 2)[1]
        fields.append({
            "field_id": field_id,
            "page_id": page_id,
            "kind": kind,
            "source_text": source_text,
            "sha256": hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
            "target_pointer": target_pointer,
        })
    return {
        "source_bundle_sha256": compact["s"],
        "fields": fields,
        "compact_payload_sha256": actual,
        "payload_parts": [p.name for p in parts],
    }


def configure_model_tag() -> None:
    if "--locale" not in sys.argv:
        return
    locale = sys.argv[sys.argv.index("--locale") + 1]
    tag = os.environ.get("WINLUMA_MODEL_TAG", "").strip()
    if not tag:
        return
    current = list(build.CFG[locale])
    current[0] = tag
    build.CFG[locale] = tuple(current)


build.payload = compact_payload
configure_model_tag()

if __name__ == "__main__":
    build.main()
