#!/usr/bin/env python3
from __future__ import annotations
import base64,gzip,json
from pathlib import Path
import common
ROOT=Path(__file__).resolve().parent
def load_payload():
    parts=sorted(ROOT.glob("payload.part*.b64"))
    if not parts:raise FileNotFoundError("No payload parts found")
    encoded="".join(p.read_text(encoding="ascii").strip() for p in parts)
    compact=json.loads(gzip.decompress(base64.b64decode(encoded)).decode("utf-8"))
    fields=[];pointers={}
    for row in compact["fields"]:
        if not isinstance(row,list) or len(row)!=4:raise RuntimeError("Invalid compact field row")
        field_id,kind,source_text,pointer=row
        page_id="_shared" if field_id.startswith("v4.shared.") else field_id.split(".",2)[1]
        fields.append({"field_id":field_id,"page_id":page_id,"kind":kind,"source_text":source_text,"sha256":common.sha256_text(source_text),"character_count":len(source_text)})
        pointers[field_id]=pointer
    if len(fields)!=537:raise RuntimeError(f"Expected 537 Promo17 fields, found {len(fields)}")
    if sum(f["kind"] in {"public_text","shared_ui"} for f in fields)!=517:raise RuntimeError("Unexpected translatable-field count")
    if sum(f["kind"] in {"internal_page_target","link_target"} for f in fields)!=20:raise RuntimeError("Unexpected protected-field count")
    return {"format":compact["format"],"source_package_sha256":compact["source_package_sha256"],"structure":compact["structure_skeleton"],"reference":{"source_revision":compact["source_revision"],"source_bundle_sha256":compact["source_bundle_sha256"],"source_manifest_sha256":compact["source_manifest_sha256"],"page_ids":compact["page_ids"],"fields":fields},"registry":compact["registry"],"pointers":pointers,"partial_targets":compact["partial_targets"],"completed_locales":compact["completed_locales"]}
