#!/usr/bin/env python3
from __future__ import annotations
import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'winluma_seo_v4_batch09_20261204'))
from batch09_runner import compact_payload
PAGE_IDS=['E01','P01','P02','P03','P04','P05','P06','E02','P07','P08','P09','P10','C01','C02','C03','C04','J01']
data=compact_payload()
fields=[f for f in data['fields'] if f['page_id']=='_shared' or f['page_id'] in PAGE_IDS]
out={'source_bundle_sha256':data['source_bundle_sha256'],'page_ids':PAGE_IDS,'fields':fields}
assert len(fields)==537,(len(fields),[(p,sum(f['page_id']==p for f in fields)) for p in PAGE_IDS])
Path('old17-export').mkdir(exist_ok=True)
Path('old17-export/old17_fields.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'result':'PASS','fields':len(fields),'source_bundle_sha256':data['source_bundle_sha256']}))
