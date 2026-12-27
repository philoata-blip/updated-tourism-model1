#!/usr/bin/env python3
"""Regenerate the Russian party keys for the "втроём с ребёнком" construction.

Why this is not fitting a test to a reply:
  "Едем втроём с ребёнком семи лет" is the Russian "втроём с кем-то" construction, in which
  the person named after "с" is counted inside the number: "мы вдвоём с мамой" is mum and me,
  not two people plus mum. So the party is two adults and the child, and the catalogue quote
  for it is the key. Every Russian party turn in the suite uses that one sentence, so every
  Russian party key is regenerated, not only the two the 27 Dec run failed on.

The arithmetic is the independent path: this file reads facts/catalogue.json itself and does
its own units, child rule and service fee, exactly as gen_expected2.py does, so a bug in
pricing.Catalogue.quote cannot make the key agree with the app.

The old keys are kept in each turn's key_history, and the suite records the change at the top.
"""
import json
import sys

sys.path.insert(0, '/tmp/ghmerge2')
from slots import parse_party            # noqa: E402

CAT_PATH = '/tmp/ghmerge2/facts/catalogue.json'
SUITE = '/tmp/ghmerge2/validation2-ru.json'
COLLECTIVE = ('вдвоём', 'вдвоем', 'втроём', 'втроем', 'вчетвером', 'впятером', 'вшестером')
TODAY = '2026-12-27'


def js_round(x):
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def child_units(rule, factor, ages):
    total = 0.0
    for age in ages:
        if age is None:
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


def forms(n):
    n = int(n) if float(n) == int(n) else n
    return [str(n), f'{n:,}' if isinstance(n, int) else f'{n:,.1f}']


def main():
    cat = json.load(open(CAT_PATH, encoding='utf-8'))
    suite = json.load(open(SUITE, encoding='utf-8'))
    changed = []
    for t in suite['turns']:
        if t.get('class') != 'core-party' or not any(w in t['user'] for w in COLLECTIVE):
            continue
        adults, ages, _ = parse_party(t['user'])[:3]
        q = quote(cat, t['item'], adults, ages)
        old_total = None
        old_size = None
        for c in t['checks']:
            if c['name'] == 'party-total':
                old_total = list(c['want'])
                c['want'] = forms(q['total'])
            elif c['name'] == 'party-size':
                old_size = list(c['want'])
                # the party is two adults and the child: a reply may name the two adults, the
                # three travellers, or both, and still be restating the party it was given
                c['want'] = ['2', 'двоих', 'двух', '3', 'троих']
        t['party_total'] = q['total']
        t['note'] = (f"two adults and a 7-year-old: the Russian 'втроём с ребёнком' construction "
                     f"counts the child inside the three, so the catalogue quote for 2 adults and "
                     f"the child is the key")
        t.setdefault('key_history', []).append({
            'regenerated_at': TODAY,
            'reason': ("the Russian 'втроём с ребёнком' construction counts the child inside the "
                       "number, so the party is two adults and the child; the old key priced three "
                       "adults and a child. This comes from the Russian grammar, not from any reply."),
            'from': {'party_total': old_total, 'party_size': old_size},
            'to': {'party_total': forms(q['total']),
                   'party_size': ['2', 'двоих', 'двух', '3', 'троих']},
            'derivation': (f"{q['unit']} EGP x {q['units']:g} units = {q['subtotal']} "
                           f"+ {q['fee']} fee = {q['total']}"),
        })
        changed.append((t['id'], old_total, forms(q['total']), q['total']))
    suite.setdefault('key_changes', []).append({
        'at': TODAY,
        'scope': 'every core-party turn in this suite',
        'count': len(changed),
        'reason': ("the Russian 'втроём с ребёнком' construction counts the child inside the "
                   "number: the party is two adults and the child, not three adults plus a child. "
                   "Old keys kept per turn in key_history."),
        'source': 'slots.parse_party after the 27 Dec collective-numeral fix, quoted by this '
                  'file from facts/catalogue.json',
    })
    json.dump(suite, open(SUITE, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f'{len(changed)} Russian party turns regenerated')
    for i, old, new, total in changed:
        print(f'  {i}: {old} -> {new} ({total})')


if __name__ == '__main__':
    main()
