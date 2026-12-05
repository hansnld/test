#!/usr/bin/env python3
from __future__ import annotations
import base64,gzip,hashlib,json
from pathlib import Path
import common
ROOT=Path(__file__).resolve().parent
EXPECTED_BASE64_SHA256='0f5933bdd3a77cd52adffd9e0328b794426ca7896349db717fea0d29b9e07f39'
EXPECTED_GZIP_SHA256='179f03df674b378a0bc2917c738ca99618340270b6e909ff0b89ebd610280173'
EXPECTED_JSON_SHA256='174620f91f1638ea7a6111ccd4fae19fde2387af26cc59ae7bd1a631f95bc8bb'
EXPECTED_CHUNKS=16

def load_payload():
    parts=sorted(ROOT.glob('payload.chunk*.b64'))
    if len(parts)!=EXPECTED_CHUNKS:
        raise FileNotFoundError(f'Expected {EXPECTED_CHUNKS} payload chunks, found {len(parts)}')
    encoded=''.join(p.read_text(encoding='ascii').strip() for p in parts)
    if hashlib.sha256(encoded.encode('ascii')).hexdigest()!=EXPECTED_BASE64_SHA256:
        raise RuntimeError('Promo17 payload base64 SHA-256 mismatch')
    compressed=base64.b64decode(encoded,validate=True)
    if hashlib.sha256(compressed).hexdigest()!=EXPECTED_GZIP_SHA256:
        raise RuntimeError('Promo17 payload gzip SHA-256 mismatch')
    raw=gzip.decompress(compressed)
    if hashlib.sha256(raw).hexdigest()!=EXPECTED_JSON_SHA256:
        raise RuntimeError('Promo17 payload JSON SHA-256 mismatch')
    compact=json.loads(raw.decode('utf-8'))
    fields=[];pointers={}
    for row in compact['fields']:
        if not isinstance(row,list) or len(row)!=4:
            raise RuntimeError('Invalid compact field row')
        field_id,kind,source_text,pointer=row
        page_id='_shared' if field_id.startswith('v4.shared.') else field_id.split('.',2)[1]
        fields.append({'field_id':field_id,'page_id':page_id,'kind':kind,'source_text':source_text,'sha256':common.sha256_text(source_text),'character_count':len(source_text)})
        pointers[field_id]=pointer
    if len(fields)!=537:
        raise RuntimeError(f'Expected 537 Promo17 fields, found {len(fields)}')
    if sum(f['kind'] in {'public_text','shared_ui'} for f in fields)!=517:
        raise RuntimeError('Unexpected translatable-field count')
    if sum(f['kind'] in {'internal_page_target','link_target'} for f in fields)!=20:
        raise RuntimeError('Unexpected protected-field count')
    return {'format':compact['format'],'source_package_sha256':compact['source_package_sha256'],'structure':compact['structure_skeleton'],'reference':{'source_revision':compact['source_revision'],'source_bundle_sha256':compact['source_bundle_sha256'],'source_manifest_sha256':compact['source_manifest_sha256'],'page_ids':compact['page_ids'],'fields':fields},'registry':compact['registry'],'pointers':pointers,'partial_targets':compact['partial_targets'],'completed_locales':compact['completed_locales']}
