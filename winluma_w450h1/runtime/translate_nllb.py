#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import re
import time
from collections import Counter
from pathlib import Path

import ctranslate2
import sentencepiece as spm

# Tokens that must remain byte-for-byte identical in Winluma interface strings.
PROTECTED_RE = re.compile(
    r"https?://[^\s<>]+|www\.[^\s<>]+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|"
    r"</?[^>]+>|&[A-Za-z0-9#]+;|\{[^{}\n]+\}|"
    r"%(?:\d+\$)?[-+#0 ']*\d*(?:\.\d+)?[bcdeEfFgGiosuxX]|"
    r"(?<!\w)(?:[€$£¥]\s*)?\d+(?:[.,:]\d+)*(?:\s*%|\s*(?:EUR|USD|GBP))?(?!\w)|"
    r"(?<!\w)(?:WINLUMA|Winluma)(?!\w)|"
    r"(?<!\w)(?:UTC|CET|CEST|Europe/Amsterdam)(?!\w)|"
    r"(?<!\w)(?:/[A-Za-z0-9._~!$&'()*+,;=:@%-]+){2,}/?"
)
SENTINEL_RE = re.compile(r"ZXQPH\d{4}QXZ")


def mask_text(text: str):
    tokens = []

    def repl(match):
        token = match.group(0)
        marker = f"ZXQPH{len(tokens):04d}QXZ"
        tokens.append(token)
        return marker

    masked = PROTECTED_RE.sub(repl, text)
    return masked, tokens


def restore_text(text: str, tokens):
    out = text
    for idx, token in enumerate(tokens):
        marker = f"ZXQPH{idx:04d}QXZ"
        # NLLB can occasionally add spaces inside an otherwise copied marker.
        flexible = r"\s*".join(re.escape(ch) for ch in marker)
        out, count = re.subn(flexible, lambda _m, t=token: t, out, count=1, flags=re.I)
        if count != 1:
            return None
    if SENTINEL_RE.search(out):
        return None
    return out


def translate_piecewise(translator, sp, text, target_code):
    parts = []
    last = 0
    for match in PROTECTED_RE.finditer(text):
        parts.append((False, text[last:match.start()]))
        parts.append((True, match.group(0)))
        last = match.end()
    parts.append((False, text[last:]))
    out = []
    translatable = [(i, s) for i, (protected, s) in enumerate(parts) if not protected and s.strip()]
    translated = {}
    if translatable:
        seqs = [sp.encode(s, out_type=str) + ['</s>', 'eng_Latn'] for _, s in translatable]
        results = translator.translate_batch(
            seqs,
            target_prefix=[[target_code]] * len(seqs),
            beam_size=1,
            max_decoding_length=160,
            batch_type='examples',
            max_batch_size=16,
            repetition_penalty=1.05,
        )
        for (index, original), result in zip(translatable, results):
            tokens = [t for t in result.hypotheses[0] if t not in {target_code, '</s>', '<s>', '<pad>'}]
            value = sp.decode(tokens)
            # Preserve exact boundary whitespace of each segment.
            value = original[: len(original) - len(original.lstrip())] + value.strip() + original[len(original.rstrip()):]
            translated[index] = value
    for i, (protected, value) in enumerate(parts):
        out.append(value if protected else translated.get(i, value))
    return ''.join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sources', required=True)
    ap.add_argument('--model', required=True)
    ap.add_argument('--shard', required=True, help='comma separated locale:nllb_code pairs')
    ap.add_argument('--output', required=True)
    args = ap.parse_args()

    sources = json.loads(Path(args.sources).read_text(encoding='utf-8'))
    locales = []
    for item in args.shard.split(','):
        locale, code = item.split(':', 1)
        locales.append((locale, code))

    out_dir = Path(args.output)
    out_dir.mkdir(parents=True, exist_ok=True)
    model_dir = Path(args.model)
    model_hash = hashlib.sha256((model_dir / 'model.bin').read_bytes()).hexdigest()
    sp = spm.SentencePieceProcessor(model_file=str(model_dir / 'sentencepiece.bpe.model'))
    translator = ctranslate2.Translator(
        str(model_dir), device='cpu', compute_type='int8', inter_threads=4, intra_threads=1
    )

    # Translate each unique English value once per locale, then project back to source IDs.
    unique_texts = list(dict.fromkeys(row['e'] for row in sources))
    prepared = []
    for text in unique_texts:
        masked, protected = mask_text(text)
        seq = sp.encode(masked, out_type=str) + ['</s>', 'eng_Latn']
        prepared.append((text, masked, protected, seq))
    prepared.sort(key=lambda item: len(item[3]))

    for locale, target_code in locales:
        started = time.time()
        translations = {}
        failures = []
        identical = 0
        batch_size = 24
        for offset in range(0, len(prepared), batch_size):
            batch = prepared[offset:offset + batch_size]
            seqs = [item[3] for item in batch]
            results = translator.translate_batch(
                seqs,
                target_prefix=[[target_code]] * len(seqs),
                beam_size=1,
                max_decoding_length=160,
                batch_type='examples',
                max_batch_size=12,
                repetition_penalty=1.05,
            )
            for (source, _masked, protected, _seq), result in zip(batch, results):
                result_tokens = [
                    token for token in result.hypotheses[0]
                    if token not in {target_code, '</s>', '<s>', '<pad>'}
                ]
                raw = sp.decode(result_tokens)
                restored = restore_text(raw, protected)
                if restored is None:
                    restored = translate_piecewise(translator, sp, source, target_code)
                # Preserve exact leading/trailing whitespace from the source.
                restored = source[: len(source) - len(source.lstrip())] + restored.strip() + source[len(source.rstrip()):]
                translations[source] = restored
                if restored.strip() == source.strip():
                    identical += 1
                # Every protected token must occur with at least the source multiplicity.
                src_tokens = Counter(PROTECTED_RE.findall(source))
                tgt_tokens = Counter(PROTECTED_RE.findall(restored))
                missing = [token for token, count in src_tokens.items() if tgt_tokens[token] < count]
                if missing:
                    failures.append({'source': source, 'missing': missing, 'target': restored})

        records = [
            {
                'source_id': row['i'],
                'target': translations[row['e']],
                'locale': locale,
                'target_code': target_code,
                'engine': 'nllb-200-distilled-600M-ct2-int8',
                'model_sha256': model_hash,
            }
            for row in sources
        ]
        payload = {
            'locale': locale,
            'target_code': target_code,
            'source_count': len(sources),
            'unique_source_count': len(unique_texts),
            'identical_count': identical,
            'protected_token_failures': failures,
            'elapsed_seconds': round(time.time() - started, 3),
            'records': records,
        }
        (out_dir / f'{locale}.json').write_text(
            json.dumps(payload, ensure_ascii=False, separators=(',', ':')), encoding='utf-8'
        )
        print(json.dumps({
            'locale': locale,
            'rows': len(records),
            'identical': identical,
            'elapsed_seconds': payload['elapsed_seconds'],
        }), flush=True)


if __name__ == '__main__':
    main()
