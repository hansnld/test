#!/usr/bin/env python3
import sys
from pathlib import Path

import qwen_batch09_runtime_patch
import qwen_batch09_aggregate
from qwen_batch09_postaudit import run_post_audit


def argument_value(name: str) -> str:
    index = sys.argv.index(name)
    return sys.argv[index + 1]

if __name__ == "__main__":
    qwen_batch09_aggregate.main()
    run_post_audit(Path(argument_value("--output-root")))
