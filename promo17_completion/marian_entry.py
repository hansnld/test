#!/usr/bin/env python3
import common,payload_runtime
common.load_payload=payload_runtime.load_payload
import marian_worker
marian_worker.main()
