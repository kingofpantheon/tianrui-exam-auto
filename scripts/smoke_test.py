#!/usr/bin/env python3
"""Repository smoke test: file presence, bank integrity, JSON shape, Python syntax."""
import json
import os
import py_compile
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skill' / 'phone-take-online-exam'
RES = SKILL / 'resources'

REQUIRED = [
    ROOT / 'README.md',
    ROOT / 'LICENSE',
    ROOT / 'prompts' / '新对话提示词.txt',
    ROOT / 'prompts' / '破甲词.md',
    SKILL / 'SKILL.md',
    RES / 'exam_auto.py',
    RES / 'ocr_match.py',
    RES / '题库.json',
    RES / '题库.txt',
    RES / '题库.doc',
    RES / '复核补充.json',
]

def main():
    missing = [str(p) for p in REQUIRED if not p.exists()]
    if missing:
        print('missing files:', missing)
        return 1

    bank = json.loads((RES / '题库.json').read_text(encoding='utf-8'))
    counts = {k: len(bank[k]) for k in ('single', 'multi', 'judge')}
    expected = {'single': 146, 'multi': 101, 'judge': 102}
    if counts != expected:
        print('bank counts mismatch:', counts, 'expected:', expected)
        return 1
    for sec in ('single', 'multi', 'judge'):
        for q in bank[sec]:
            if not q.get('answer'):
                print('empty answer:', sec, q.get('n'))
                return 1
            if sec != 'judge' and len(q.get('options') or {}) < 3:
                print('bad options:', sec, q.get('n'))
                return 1

    supp = json.loads((RES / '复核补充.json').read_text(encoding='utf-8'))
    if not isinstance(supp.get('items'), list):
        print('supplement items missing')
        return 1
    for it in supp['items']:
        if not it.get('bank_id') or not it.get('ocr_norm'):
            print('bad supplement item:', it.get('bank_id'))
            return 1

    for py in (RES / 'exam_auto.py', RES / 'ocr_match.py'):
        py_compile.compile(str(py), doraise=True)

    print(f'OK: bank={sum(counts.values())} (single={counts["single"]}, multi={counts["multi"]}, judge={counts["judge"]}), supplement={len(supp["items"])}')
    return 0

if __name__ == '__main__':
    sys.exit(main())
