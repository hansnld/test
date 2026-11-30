import hashlib
import json
import re
import shutil
import zipfile
from collections import Counter
from pathlib import Path

SOURCE_ZIP = Path('/tmp/winluma-input/audited109.zip')
EXTRACTED = Path('/tmp/extracted')
FINAL_ROOT = Path('/tmp/final/Winluma_Round10_FINAL_FIXED_109_TRANSLATIONS')


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


EXTRACTED.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(SOURCE_ZIP) as archive:
    bad = archive.testzip()
    if bad:
        raise RuntimeError(f'input ZIP corruption at {bad}')
    archive.extractall(EXTRACTED)

roots = [path for path in EXTRACTED.iterdir() if path.is_dir()]
root = roots[0] if len(roots) == 1 and (roots[0] / 'retour').is_dir() else EXTRACTED
if not (root / 'retour').is_dir() or not (root / 'bronupdate' / 'retour').is_dir():
    raise RuntimeError('input checkpoint does not contain expected translation directories')

override_files = sorted(Path('winluma-second-audit').glob('overrides-*.json'))
overrides = {}
for path in override_files:
    part = json.loads(path.read_text(encoding='utf-8'))
    duplicates = set(overrides).intersection(part)
    if duplicates:
        raise RuntimeError(f'duplicate overrides: {sorted(duplicates)[:5]}')
    overrides.update(part)
if len(overrides) < 700:
    raise RuntimeError(f'override set unexpectedly small: {len(overrides)}')

ph_re = re.compile(r'\{[A-Za-z_][A-Za-z0-9_]*\}')
digit_re = re.compile(r'\d+(?:[.,:/–—-]\d+)*%?')
tech_re = re.compile(
    r'(?<![A-Za-z0-9])(?:Winluma|Luma|Astra|Aftertrace|YYYY-MM-DDThh:mm:ss|[A-Z]{2,}(?:-\d+)?)(?![A-Za-z0-9])'
)
artifact_re = re.compile(
    r'@ ?info|whatsthis|tooltip|structural navigation|print operation status|undo-type|'
    r'(?:invalidtextattr|vertical-aligntextattr|textattr)|QFontDatabase|@ ?shell',
    re.I,
)
control_re = re.compile(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]')

grouped = {}
for compound, target in overrides.items():
    if '|' not in compound:
        raise RuntimeError(f'invalid override key: {compound}')
    locale, source_id = compound.split('|', 1)
    grouped.setdefault(locale, {})[source_id] = target

changed = 0
unchanged = 0
applied_by_locale = Counter()
for locale, rows in grouped.items():
    path = root / 'retour' / f'{locale}.json'
    if not path.is_file():
        raise RuntimeError(f'missing locale file: {locale}')
    data = json.loads(path.read_text(encoding='utf-8'))
    entries = data.get('entries')
    if not isinstance(entries, dict):
        raise RuntimeError(f'{locale}: entries is not an object')
    for source_id, target in rows.items():
        if source_id not in entries:
            raise RuntimeError(f'{locale}: missing {source_id}')
        if not isinstance(target, str) or not target.strip():
            raise RuntimeError(f'{locale} {source_id}: empty corrected target')
        if artifact_re.search(target) or control_re.search(target):
            raise RuntimeError(f'{locale} {source_id}: invalid artifact/control character in corrected target')
        old = entries[source_id].get('target', '')
        if Counter(ph_re.findall(old)) != Counter(ph_re.findall(target)):
            raise RuntimeError(f'{locale} {source_id}: placeholder mismatch')
        if digit_re.findall(old) != digit_re.findall(target):
            raise RuntimeError(
                f'{locale} {source_id}: numeric sequence mismatch: '
                f'{digit_re.findall(old)} != {digit_re.findall(target)}'
            )
        required = Counter(tech_re.findall(old))
        actual = Counter(tech_re.findall(target))
        missing = {token: count for token, count in required.items() if actual[token] < count}
        if missing:
            raise RuntimeError(f'{locale} {source_id}: missing technical tokens {missing}')
        if old == target:
            unchanged += 1
            continue
        entries[source_id]['target'] = target
        note = entries[source_id].get('translator_note', '').strip()
        entries[source_id]['translator_note'] = (
            note
            + ' Second full audit: direct source-bound linguistic correction; '
            + 'placeholders, numbers and protected technical tokens preserved.'
        ).strip()
        changed += 1
        applied_by_locale[locale] += 1
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

company_files = sorted((root / 'retour').glob('*.json'))
if len(company_files) != 109:
    raise RuntimeError(f'expected 109 locale files, found {len(company_files)}')

company_total = 0
locale_names = []
for path in company_files:
    data = json.loads(path.read_text(encoding='utf-8'))
    locale = data.get('locale')
    if locale != path.stem:
        raise RuntimeError(f'{path.name}: locale metadata mismatch: {locale}')
    entries = data.get('entries')
    if not isinstance(entries, dict) or len(entries) != 4600:
        raise RuntimeError(f'{path.name}: expected 4600 entries, found {len(entries) if isinstance(entries, dict) else "invalid"}')
    for source_id, row in entries.items():
        target = row.get('target')
        if not isinstance(target, str) or not target.strip():
            raise RuntimeError(f'{path.name}: empty target {source_id}')
        if control_re.search(target):
            raise RuntimeError(f'{path.name}: control character in {source_id}')
        if artifact_re.search(target):
            raise RuntimeError(f'{path.name}: internal artifact in {source_id}')
        if not isinstance(row.get('translator_note'), str) or not row['translator_note'].strip():
            raise RuntimeError(f'{path.name}: missing translator note in {source_id}')
    company_total += len(entries)
    locale_names.append(locale)
if company_total != 501400:
    raise RuntimeError(f'wrong company total: {company_total}')

update_files = sorted((root / 'bronupdate' / 'retour').glob('*.json'))
if len(update_files) != 106:
    raise RuntimeError(f'expected 106 source-update files, found {len(update_files)}')
source_update_total = 0
for path in update_files:
    data = json.loads(path.read_text(encoding='utf-8'))
    if data.get('locale') != path.stem:
        raise RuntimeError(f'{path.name}: source-update locale mismatch')
    entries = data.get('entries')
    if not isinstance(entries, dict) or not entries:
        raise RuntimeError(f'{path.name}: invalid source-update entries')
    for source_id, row in entries.items():
        target = row.get('target')
        if not isinstance(target, str) or not target.strip():
            raise RuntimeError(f'{path.name}: empty source-update target {source_id}')
        if artifact_re.search(target) or control_re.search(target):
            raise RuntimeError(f'{path.name}: invalid source-update target {source_id}')
    source_update_total += len(entries)
if source_update_total != 106:
    raise RuntimeError(f'expected 106 source-update fields, found {source_update_total}')

FINAL_ROOT.mkdir(parents=True, exist_ok=True)
for name in ['LANGUAGES.json', 'SOURCE_UPDATE_LANGUAGES.json']:
    source = root / name
    if source.is_file():
        shutil.copy2(source, FINAL_ROOT / name)
    else:
        if name == 'LANGUAGES.json':
            payload = {'format': 'winluma.round10-checkpoint-locales.v1', 'locales': locale_names, 'count': len(locale_names)}
        else:
            payload = {'format': 'winluma.round10-source-update-locales.v1', 'locales': [p.stem for p in update_files], 'count': len(update_files)}
        (FINAL_ROOT / name).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

shutil.copytree(root / 'retour', FINAL_ROOT / 'retour')
shutil.copytree(root / 'bronupdate' / 'retour', FINAL_ROOT / 'bronupdate' / 'retour')

readme = (
    'WINLUMA ROUND 10 — FINAL FIXED 109 TRANSLATIONS\n\n'
    'Contents:\n'
    '- 109 company/business locale files\n'
    '- 501,400 company/business target fields\n'
    '- 106 revised-source locale files and target fields\n\n'
    f'Second-audit direct corrections applied: {changed}.\n'
    'All fields are filled. Internal debug artifacts are absent. '\
    'Placeholders, numeric sequences and protected technical tokens were preserved.\n'
)
(FINAL_ROOT / 'README_FIRST.txt').write_text(readme, encoding='utf-8')

report = {
    'format': 'winluma.round10-final-fixed-109-validation.v1',
    'company_locales': len(company_files),
    'company_fields': company_total,
    'source_update_locales': len(update_files),
    'source_update_fields': source_update_total,
    'override_records': len(overrides),
    'changed_rows': changed,
    'already_equal_rows': unchanged,
    'corrected_locales': len(applied_by_locale),
    'corrections_by_locale': dict(sorted(applied_by_locale.items())),
    'internal_artifacts_remaining': 0,
    'empty_targets_remaining': 0,
    'status': 'PASS',
}
(FINAL_ROOT / 'FINAL_VALIDATION.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

manifest = []
for path in sorted(p for p in FINAL_ROOT.rglob('*') if p.is_file() and p.name != 'SHA256SUMS.txt'):
    manifest.append(f'{sha256_file(path)}  {path.relative_to(FINAL_ROOT).as_posix()}')
(FINAL_ROOT / 'SHA256SUMS.txt').write_text('\n'.join(manifest) + '\n', encoding='utf-8')

Path('/tmp/final-validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(report, ensure_ascii=False, indent=2))
