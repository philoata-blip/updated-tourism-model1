#!/usr/bin/env python3
"""A second, independent path to the expected answers.

It imports nothing from the app: it reads facts/catalogue.json itself and does the
arithmetic itself (unit price x units, child rule, service fee with the catalogue's own
formula), so a bug in pricing.Catalogue.quote cannot make the key agree with itself.

    python3 gen_expected2.py            # writes expected-answers2.json and prints the diff
"""
import json

CAT_PATH = '/tmp/work/live/tourism-web/tourism-model/facts/catalogue.json'
LANGS = ('ar', 'en', 'fr', 'it', 'de', 'ru')


def js_round(x):
    """The catalogue's fee formula rounds half up, the way the sheet's spreadsheet does."""
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def child_units(rule, factor, ages):
    """Units a set of children adds, straight from the rule written in the row."""
    total = 0.0
    for age in ages:
        if age is None:
            # unknown age: the safe amount, never less
            total += 1.0 if (factor == 0 or factor is None) else factor
        elif age >= 12:
            total += 1.0
        elif factor is None:
            total += 1.0
        elif factor == 0:
            total += 0.0 if age < 6 else 1.0
        else:
            total += factor
    return total


def quote(cat, item_id, adults, ages):
    it = {i['id']: i for i in cat['items']}[item_id]
    unit = it['price_egp']
    units = adults + child_units(it.get('child_rule'), it.get('child_factor'), ages)
    amount = unit * units
    fee = max(cat['fee']['min_egp'], js_round(amount * cat['fee']['rate']))
    return {'unit': unit, 'units': units, 'subtotal': amount, 'fee': fee,
            'total': amount + fee}


def main():
    cat = json.load(open(CAT_PATH, encoding='utf-8'))
    out = {}
    for it in cat['items']:
        for lang in LANGS:
            one = quote(cat, it['id'], 1, [])
            three = quote(cat, it['id'], 3, [7])
            out[f"{it['id']}|price1|{lang}"] = one['total']
            out[f"{it['id']}|party3+7|{lang}"] = three['total']
    json.dump(out, open('/tmp/work/expected-answers2.json', 'w'), ensure_ascii=False, indent=1)

    # diff the party totals against the keys the suites carry today
    diffs = []
    for lang in LANGS:
        suite = json.load(open(f'/tmp/work/langsuite/validation2-{lang}.json', encoding='utf-8'))
        for t in suite['turns']:
            if t['class'] != 'core-party':
                continue
            mine = quote(cat, t['item'], 3, [7])['total']
            key = None
            for c in t.get('checks') or []:
                if c['name'] == 'party-total':
                    key = c['want'][0]
            if key is None:
                continue
            if str(mine) != str(key).replace(',', ''):
                diffs.append((lang, t['id'], key, mine))
    print(f'{len(out)} figures written; party keys that disagree with the independent path: {len(diffs)}')
    for d in diffs:
        print('  ', d)


if __name__ == '__main__':
    main()
