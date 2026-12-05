#!/usr/bin/env python3
from __future__ import annotations

import re
from collections import Counter

import qwen_batch09_worker as worker

worker.PROTECTED_RE = re.compile(
    "(" + "|".join(
        [worker.URL, worker.EMAIL, worker.PLACEHOLDER, worker.HTML, worker.FORMULA, worker.DATE, worker.NUMBER]
        + [re.escape(value) for value in worker.PROTECTED_TERMS]
    ) + ")"
)

def exact_case_technical_errors(source: str, target: str) -> list[str]:
    errors: list[str] = []
    if worker.numeric_signature(source) != worker.numeric_signature(target):
        errors.append("numeric_token_multiset")
    for name, pattern in [
        ("url", worker.URL), ("email", worker.EMAIL),
        ("placeholder", worker.PLACEHOLDER), ("html", worker.HTML),
        ("formula", worker.FORMULA), ("date", worker.DATE),
    ]:
        if Counter(re.findall(pattern, source)) != Counter(re.findall(pattern, target)):
            errors.append(name + "_multiset")
    for symbol in ("%", "€", "$", "£"):
        if source.count(symbol) != target.count(symbol):
            errors.append("symbol_count:" + symbol)
    for term in worker.PROTECTED_TERMS:
        if term in source and term not in target:
            errors.append("protected_term:" + term)
    return errors

worker.technical_errors = exact_case_technical_errors

_original_system_prompt = worker.QwenClient.system_prompt

def strengthened_system_prompt(self, mode: str) -> str:
    return _original_system_prompt(self, mode) + (
        " Preserve every quantity expressed in words as well as every protected digit: for example fourteen, five, seven days, twenty friendships, fifty points, or one hundred percent must never become a different quantity."
        " Preserve every sentence and logical relationship in the source field; do not merge away exceptions, timing rules, examples, or caveats."
    )

worker.QwenClient.system_prompt = strengthened_system_prompt

def run_worker() -> None:
    worker.main()
