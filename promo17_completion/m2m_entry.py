#!/usr/bin/env python3
import common,payload_runtime
common.load_payload=payload_runtime.load_payload
import m2m_worker
m2m_worker.main()
