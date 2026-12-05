#!/usr/bin/env python3
from __future__ import annotations

import base64
import copy
import gzip
import hashlib
import html
import json
import random
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parent

PROTECTED_NAMES = [
    "WINLUMA",
    "Dreams",
    "Slogan Studio",
    "Jumping Jack",
    "Pink Dot",
    "Royal Crown Deluxe",
    "Royal Crown",
    "Royal Vault",
    "AFTERTRACE",
    "DOUBLE",
    "FULL CLAIM",
    "W1",
    "AD50",
    "YouTube",
    "My achievements",
    "Mystery Prize",
    "Mystery Prizes",
    "Winners Club",
    "Winner of Winners",
    "Uitmail",
]
PROTECTED_NAMES.sort(key=len, reverse=True)

URL_RE = r"https?://[^\s)\]>]+"
EMAIL_RE = r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}"
PLACEHOLDER_RE = r"\{[^{}]+\}|%\d*\$?[sdif]|:\w+"
HTML_RE = r"</?[^>]+>|&[A-Za-z0-9#]+;"
DATE_RE = r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?)?"
FORMULA_RE = r"\d+(?:[.,]\d+)?\s*[×x*]\s*\d+(?:[.,]\d+)?\s*\+\s*\d+(?:[.,]\d+)?\s*=\s*\d+(?:[.,]\d+)?"
NUMBER_RE = r"(?:[€$£]\s*)?\d+(?:[.,]\d+)*(?:\s*%|\s*(?:EUR|USD|MiB|KiB))?"
NAMES_RE = "|".join(re.escape(x) for x in PROTECTED_NAMES)
PROTECTED_RE = re.compile(
    f"({URL_RE}|{EMAIL_RE}|{PLACEHOLDER_RE}|{HTML_RE}|{FORMULA_RE}|{DATE_RE}|{NUMBER_RE}|{NAMES_RE})",
    re.IGNORECASE,
)

DIGIT_TRANSLATION = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹",
    "01234567890123456789",
)

SCRIPT_RANGES = {
    "Greek": [(0x0370, 0x03FF), (0x1F00, 0x1FFF)],
    "Cyrillic": [(0x0400, 0x052F)],
    "Arabic": [(0x0600, 0x06FF), (0x0750, 0x077F), (0x08A0, 0x08FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF)],
    "Devanagari": [(0x0900, 0x097F)],
    "Bengali": [(0x0980, 0x09FF)],
    "Gurmukhi": [(0x0A00, 0x0A7F)],
    "Tamil": [(0x0B80, 0x0BFF)],
    "Sinhala": [(0x0D80, 0x0DFF)],
    "Thai": [(0x0E00, 0x0E7F)],
    "Lao": [(0x0E80, 0x0EFF)],
    "Tibetan": [(0x0F00, 0x0FFF)],
    "Myanmar": [(0x1000, 0x109F), (0xAA60, 0xAA7F)],
    "Georgian": [(0x10A0, 0x10FF), (0x2D00, 0x2D2F), (0x1C90, 0x1CBF)],
    "Hangul": [(0x1100, 0x11FF), (0x3130, 0x318F), (0xAC00, 0xD7AF)],
    "Ethiopic": [(0x1200, 0x137F)],
    "Cherokee": [(0x13A0, 0x13FF), (0xAB70, 0xABBF)],
    "Khmer": [(0x1780, 0x17FF)],
    "Mongolian": [(0x1800, 0x18AF)],
    "Japanese": [(0x3040, 0x30FF), (0x31F0, 0x31FF), (0x4E00, 0x9FFF)],
    "Chinese": [(0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xF900, 0xFAFF)],
    "Armenian": [(0x0530, 0x058F)],
    "Hebrew": [(0x0590, 0x05FF)],
    "Thaana": [(0x0780, 0x07BF)],
}

EXPECTED_SCRIPT = {
    "el-GR": "Greek",
    "mk-MK": "Cyrillic",
    "ru-RU": "Cyrillic",
    "bg-BG": "Cyrillic",
    "uk-UA": "Cyrillic",
    "sr-RS": "Cyrillic",
    "kk-KZ": "Cyrillic",
    "tg-TJ": "Cyrillic",
    "mn-MN": "Cyrillic",
    "fa-IR": "Arabic",
    "ur-PK": "Arabic",
    "ckb-Arab": "Arabic",
    "pnb-Arab-PK": "Arabic",
    "ps-AF": "Arabic",
    "arz-EG": "Arabic",
    "apc-Arab": "Arabic",
    "ary-MA": "Arabic",
    "arq-DZ": "Arabic",
    "skr-Arab-PK": "Arabic",
    "sd-Arab-PK": "Arabic",
    "acm-IQ": "Arabic",
    "afb-Arab": "Arabic",
    "aeb-TN": "Arabic",
    "apd-SD": "Arabic",
    "ug-Arab-CN": "Arabic",
    "hi-IN": "Devanagari",
    "ne-NP": "Devanagari",
    "bho-IN": "Devanagari",
    "mai-IN": "Devanagari",
    "bn-BD": "Bengali",
    "as-IN": "Bengali",
    "pa-Guru-IN": "Gurmukhi",
    "ta-LK": "Tamil",
    "si-LK": "Sinhala",
    "th-TH": "Thai",
    "lo-LA": "Lao",
    "dz-BT": "Tibetan",
    "my-MM": "Myanmar",
    "ka-GE": "Georgian",
    "ko-KR": "Hangul",
    "am-ET": "Ethiopic",
    "km-KH": "Khmer",
    "ja-JP": "Japanese",
    "zh-CN": "Chinese",
    "zh-TW": "Chinese",
    "yue-Hant-HK": "Chinese",
    "nan-TW": "Chinese",
    "hak-TW": "Chinese",
    "wuu-CN": "Chinese",
    "hy-AM": "Armenian",
    "he-IL": "Hebrew",
    "dv-MV": "Thaana",
}


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def load_payload() -> dict[str, Any]:
    parts = sorted(ROOT.glob("payload.part*.b64"))
    if not parts:
        raise FileNotFoundError("No payload parts found")
    encoded = "".join(p.read_text(encoding="ascii").strip() for p in parts)
    return json.loads(gzip.decompress(base64.b64decode(encoded)).decode("utf-8"))


def json_pointer_get(obj: Any, pointer: str) -> Any:
    cur = obj
    if pointer in ("", "/"):
        return cur
    for part in pointer.lstrip("/").split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    return cur


def json_pointer_set(obj: Any, pointer: str, value: Any) -> None:
    parts = pointer.lstrip("/").split("/")
    cur = obj
    for part in parts[:-1]:
        part = part.replace("~1", "/").replace("~0", "~")
        cur = cur[int(part)] if isinstance(cur, list) else cur[part]
    last = parts[-1].replace("~1", "/").replace("~0", "~")
    if isinstance(cur, list):
        cur[int(last)] = value
    else:
        cur[last] = value


def protected_tokens(text: str) -> list[str]:
    return [m.group(0) for m in PROTECTED_RE.finditer(text)]


def mask_text(text: str, variant: int = 0) -> tuple[str, dict[str, str]]:
    mapping: dict[str, str] = {}

    def repl(match: re.Match[str]) -> str:
        idx = len(mapping)
        if variant == 0:
            marker = f"ZXQ{idx:03d}QXZ"
        elif variant == 1:
            marker = f"XQZ{idx:03d}ZQX"
        else:
            marker = f"PHX{idx:03d}XHP"
        mapping[marker] = match.group(0)
        return marker

    return PROTECTED_RE.sub(repl, text), mapping


def _marker_pattern(marker: str) -> re.Pattern[str]:
    chars = []
    for ch in marker:
        if ch.isalnum():
            chars.append(re.escape(ch))
            chars.append(r"[\s\-_.,:;]*")
        else:
            chars.append(re.escape(ch))
    return re.compile("".join(chars), re.IGNORECASE)


def restore_markers(text: str, mapping: dict[str, str]) -> str | None:
    result = text
    for marker, original in mapping.items():
        if marker in result:
            result = result.replace(marker, original)
            continue
        found = _marker_pattern(marker).search(result)
        if not found:
            return None
        result = result[: found.start()] + original + result[found.end() :]
    return result.strip()


def normalize_digits(text: str) -> str:
    return text.translate(DIGIT_TRANSLATION)


def contract_errors(source: str, target: str) -> list[str]:
    errors: list[str] = []
    source_tokens = protected_tokens(source)
    target_norm = normalize_digits(target)
    for token in source_tokens:
        if token not in target and normalize_digits(token) not in target_norm:
            errors.append(f"missing_protected:{token}")
    for label, pattern in (
        ("url", URL_RE),
        ("email", EMAIL_RE),
        ("placeholder", PLACEHOLDER_RE),
    ):
        for token in re.findall(pattern, source):
            if token not in target:
                errors.append(f"missing_{label}:{token}")
    return errors


def script_count(text: str, script: str) -> int:
    ranges = SCRIPT_RANGES.get(script, [])
    return sum(any(start <= ord(ch) <= end for start, end in ranges) for ch in text)


def locale_info(payload: dict[str, Any], locale: str) -> dict[str, Any]:
    for row in payload["registry"]:
        if row["locale"] == locale:
            return row
    raise KeyError(locale)


def source_field_map(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f["field_id"]: f for f in payload["reference"]["fields"]}


def build_package(
    payload: dict[str, Any],
    locale: str,
    targets: dict[str, str],
    engine: dict[str, Any],
    review_status: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    info = locale_info(payload, locale)
    fields = payload["reference"]["fields"]
    structure = copy.deepcopy(payload["structure"])
    pages_by_id = {p["page_id"]: p for p in structure["pages"]}
    bindings: dict[str, list[str]] = {}
    critical: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []

    for field in fields:
        fid = field["field_id"]
        source = field["source_text"]
        kind = field["kind"]
        target = targets.get(fid, "")
        if kind in {"internal_page_target", "link_target"}:
            target = source
        if not isinstance(target, str) or not target.strip():
            critical.append({"field_id": fid, "type": "empty_target"})
            target = source
        target = target.strip()
        if sha256_text(source) != field["sha256"]:
            critical.append({"field_id": fid, "type": "source_hash_mismatch"})
        if kind in {"internal_page_target", "link_target"} and target != source:
            critical.append({"field_id": fid, "type": "protected_target_changed"})
        if kind in {"public_text", "shared_ui"}:
            errs = contract_errors(source, target)
            if errs:
                critical.append({"field_id": fid, "type": "technical_contract", "errors": errs})
            if len(source) >= 80 and source.casefold() == target.casefold():
                warnings.append({"field_id": fid, "type": "source_identical_long_text"})
            if len(source) >= 120:
                ratio = len(target) / max(1, len(source))
                if ratio < 0.18:
                    warnings.append({"field_id": fid, "type": "very_short_target", "ratio": ratio})
                elif ratio > 4.5:
                    warnings.append({"field_id": fid, "type": "very_long_target", "ratio": ratio})

        pointer = payload["pointers"][fid]
        if field["page_id"] == "_shared":
            json_pointer_set(structure, pointer, target)
        else:
            json_pointer_set(pages_by_id[field["page_id"]], pointer, target)
        bindings[fid] = [field["sha256"], sha256_text(target), pointer]

    all_translated = "\n".join(
        targets.get(f["field_id"], "")
        for f in fields
        if f["kind"] in {"public_text", "shared_ui"}
    )
    expected_script = EXPECTED_SCRIPT.get(locale)
    count = script_count(all_translated, expected_script) if expected_script else None
    if expected_script and count is not None and count < 80:
        critical.append(
            {
                "type": "expected_script_insufficient",
                "script": expected_script,
                "count": count,
            }
        )

    long_targets: defaultdict[str, list[str]] = defaultdict(list)
    for f in fields:
        if f["kind"] in {"public_text", "shared_ui"} and len(f["source_text"]) >= 80:
            t = targets.get(f["field_id"], "").strip()
            if t:
                long_targets[t].append(f["field_id"])
    for target, ids in long_targets.items():
        if len(ids) >= 4:
            warnings.append(
                {
                    "type": "repeated_long_target",
                    "field_ids": ids,
                    "target_sha256": sha256_text(target),
                }
            )

    package = {
        "format": "WINLUMA Promo 17 translation content v1",
        "source_revision": payload["reference"]["source_revision"],
        "source_bundle_sha256": payload["reference"]["source_bundle_sha256"],
        "source_manifest_sha256": payload["reference"]["source_manifest_sha256"],
        "locale": locale,
        "language": info["language"],
        "direction": info["direction"],
        "fresh_page_drafts": 17,
        "assigned_pages": 17,
        "review_status": review_status,
        "engine": engine,
        "shared_copy": structure["shared_copy"],
        "pages": structure["pages"],
        "bindings_columns": ["english_sha256", "target_sha256", "relative_json_pointer"],
        "bindings": bindings,
    }
    validation = {
        "result": "PASS" if not critical else "FAIL",
        "locale": locale,
        "language": info["language"],
        "pages": len(package["pages"]),
        "fields": len(bindings),
        "translated_fields": sum(
            f["kind"] in {"public_text", "shared_ui"} for f in fields
        ),
        "protected_fields": sum(
            f["kind"] in {"internal_page_target", "link_target"} for f in fields
        ),
        "critical_issue_count": len(critical),
        "warning_count": len(warnings),
        "expected_script": expected_script,
        "expected_script_character_count": count,
        "critical_issues": critical,
        "warnings": warnings,
        "native_human_review": False,
    }
    return package, validation


def render_html(package: dict[str, Any]) -> str:
    direction = package["direction"]
    lang = package["locale"]
    title = f"WINLUMA Promo 17 — {package['language']}"
    out = [
        "<!doctype html>",
        f'<html lang="{html.escape(lang)}" dir="{html.escape(direction)}">',
        '<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>{html.escape(title)}</title>",
        "<style>body{font-family:Arial,sans-serif;line-height:1.55;max-width:980px;margin:auto;padding:2rem;color:#10243e}article{border-top:3px solid #ff850a;padding-top:1.5rem;margin-top:3rem}h1{font-size:2rem}.lead{font-size:1.12rem;color:#314b68}.meta{color:#667;font-size:.9rem}.cta{font-weight:bold}.related{border-top:1px solid #ccd5e0;padding-top:1rem}</style></head><body>",
        f"<h1>{html.escape(title)}</h1>",
        f"<p class='meta'>AI-produced translation draft. Native-human linguistic certification is not claimed.</p>",
        "<nav><ol>",
    ]
    for page in package["pages"]:
        out.append(
            f'<li><a href="#{html.escape(page["page_id"])}">{html.escape(page["page_id"])} — {html.escape(page["h1"])}</a></li>'
        )
    out.append("</ol></nav>")
    faq_heading = package["shared_copy"]["faq_heading"]
    related_heading = package["shared_copy"]["related_heading"]
    for page in package["pages"]:
        out.append(f'<article id="{html.escape(page["page_id"])}">')
        out.append(f"<p class='meta'>{html.escape(page['page_id'])}</p>")
        out.append(f"<h1>{html.escape(page['h1'])}</h1>")
        out.append(f"<p class='lead'>{html.escape(page['dek'])}</p>")
        for section in page.get("sections", []):
            out.append(f"<section><h2>{html.escape(section.get('heading',''))}</h2>")
            for para in section.get("paragraphs", []):
                out.append(f"<p>{html.escape(para)}</p>")
            bullets = section.get("bullets", [])
            if bullets:
                out.append("<ul>")
                out.extend(f"<li>{html.escape(x)}</li>" for x in bullets)
                out.append("</ul>")
            links = section.get("links", [])
            if links:
                out.append("<ul>")
                for link in links:
                    label = link.get("label", "")
                    target = link.get("target_page_id") or link.get("url") or "#"
                    href = f"#{target}" if link.get("target_page_id") else target
                    out.append(f'<li><a href="{html.escape(href)}">{html.escape(label)}</a></li>')
                out.append("</ul>")
            out.append("</section>")
        if page.get("faqs"):
            out.append(f"<section><h2>{html.escape(faq_heading)}</h2>")
            for faq in page["faqs"]:
                out.append(f"<h3>{html.escape(faq.get('question',''))}</h3>")
                out.append(f"<p>{html.escape(faq.get('answer',''))}</p>")
            out.append("</section>")
        cta = page.get("cta", {})
        if cta:
            target = cta.get("target_page_id") or cta.get("url") or cta.get("core_path") or "#"
            href = f"#{target}" if cta.get("target_page_id") else target
            out.append(f'<p class="cta"><a href="{html.escape(href)}">{html.escape(cta.get("label",""))}</a></p>')
        related = page.get("related_page_ids", [])
        if related:
            out.append(f"<p class='related'><strong>{html.escape(related_heading)}</strong>: {html.escape(', '.join(related))}</p>")
        out.append("</article>")
    out.append("</body></html>")
    return "\n".join(out)


def write_locale_output(
    payload: dict[str, Any],
    locale: str,
    targets: dict[str, str],
    engine: dict[str, Any],
    review_status: str,
    output_root: Path,
) -> None:
    package, validation = build_package(payload, locale, targets, engine, review_status)
    locale_dir = output_root / locale
    locale_dir.mkdir(parents=True, exist_ok=True)
    (locale_dir / "translation.json").write_text(
        json.dumps(package, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (locale_dir / "validation.json").write_text(
        json.dumps(validation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (locale_dir / "read.html").write_text(render_html(package), encoding="utf-8")
    fields = payload["reference"]["fields"]
    random.seed(17000 + sum(ord(c) for c in locale))
    candidates = [
        f
        for f in fields
        if f["kind"] in {"public_text", "shared_ui"}
    ]
    high_risk_re = re.compile(
        r"(Everyone has a dream|we try to make one come true|80%|AD50|W1|FULL CLAIM|DOUBLE|claim deadline|birthday|Mystery|United States|cash prize|physical prize|14\s*[×x]\s*2\s*\+\s*5\s*=\s*33)",
        re.IGNORECASE,
    )
    high = [f for f in candidates if high_risk_re.search(f["source_text"])]
    rest = [f for f in candidates if f not in high]
    sample_fields = list({f["field_id"]: f for f in high[:35] + random.sample(rest, min(25, len(rest)))}.values())
    qa = {
        "locale": locale,
        "language": package["language"],
        "review_level": review_status,
        "sample_count": len(sample_fields),
        "sample": [
            {
                "field_id": f["field_id"],
                "source": f["source_text"],
                "target": targets.get(f["field_id"], f["source_text"]),
            }
            for f in sample_fields
        ],
    }
    (locale_dir / "qa_sample.json").write_text(
        json.dumps(qa, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (locale_dir / "README.txt").write_text(
        f"{locale} — {package['language']}\n"
        "17 pages, 537 source-bound fields: 517 translated and 20 exact protected targets.\n"
        "AI-produced draft; native-human linguistic certification is not claimed.\n",
        encoding="utf-8",
    )
    zip_path = output_root / f"WINLUMA_PROMO17_{locale}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(locale_dir.rglob("*")):
            if path.is_file():
                zf.write(path, arcname=f"{locale}/{path.relative_to(locale_dir).as_posix()}")
    with zipfile.ZipFile(zip_path) as zf:
        bad = zf.testzip()
        if bad:
            raise RuntimeError(f"ZIP CRC failure: {bad}")
    if validation["result"] != "PASS":
        raise RuntimeError(json.dumps(validation, ensure_ascii=False)[:20000])
