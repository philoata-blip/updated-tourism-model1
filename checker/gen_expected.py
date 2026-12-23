#!/usr/bin/env python3
"""Expected answers for every item x 5 core classes x 6 languages, from the catalogue only.

Runs the deterministic rule layer (client_view answers + invoice quote sentence), with no
model call anywhere. Anything that comes back empty is a question the rules cannot answer
on their own, which is a gap the suites would otherwise spend quota discovering.
"""
import json, sys, collections
sys.path.insert(0, '/tmp/work/live/tourism-web/tourism-model')
import client_view as cv
from invoice import party_text
from pricing import Catalogue

CAT = Catalogue()
LANGS = ('ar', 'en', 'fr', 'it', 'de', 'ru')
CLASSES = ('price', 'duration', 'includes', 'start', 'pickup')

def expected(item_id, klass, lang):
    it = CAT.items.get(item_id) or {}
    if klass == 'price':
        q = CAT.quote([item_id], 1, [], lang)
        return party_text(q, lang) if q.get('lines') else None
    if klass == 'duration':
        if it.get('duration_hours'):
            return cv.duration_answer(item_id, lang)
        return (it.get('duration_text') or {}).get(lang)
    if klass == 'includes':
        return cv.includes_answer(item_id, lang)
    if klass == 'start':
        if it.get('duration_hours'):
            return cv.sheet_answer('start_time', lang)
        return (it.get('service_start_text') or {}).get(lang)
    if klass == 'pickup':
        return cv.pickup_answer(item_id, lang)
    return None

def main():
    out = {}
    gaps = []
    for item_id in CAT.items:
        for klass in CLASSES:
            for lang in LANGS:
                ans = expected(item_id, klass, lang)
                out[f'{item_id}|{klass}|{lang}'] = ans
                if not ans:
                    gaps.append((item_id, klass, lang))
    json.dump(out, open('/tmp/work/expected-answers.json', 'w'), ensure_ascii=False, indent=1)
    print(f'{len(out)} expected answers, {len(gaps)} gaps')
    by = collections.Counter((k, l) for _, k, l in gaps)
    for (k, l), n in sorted(by.items()):
        print(f'  {k:9s} {l}  {n} items')
    ids = collections.Counter(i for i, _, _ in gaps)
    if ids:
        print('items with gaps:', dict(ids.most_common(10)))

if __name__ == '__main__':
    main()
