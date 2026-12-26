#!/usr/bin/env python3
"""Score the fresh set against its own independently computed keys.

The frozen checker decides party totals from its own convention (3 adults and a child of 7),
which is not the party these questions state, so the fresh set is scored here instead, against
the keys gen_expected2's path produced for the exact party in each question.

Rule, stated so it can be checked:
  number   the value must appear in the reply, with thousands separators ignored
  any_word at least one of the wanted words must appear, case-insensitive
"""
import json, re, sys

def norm(t):
    t = (t or '').lower()
    t = t.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '012345678901234567890123456789'[:len('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸٩')]))
    t = re.sub(r'(?<=\d)[,\u00a0\u202f ](?=\d\d\d\b)', '', t)
    return t

def check(reply, turn):
    text = norm(reply)
    reasons = []
    for c in turn['checks']:
        want = c['want']
        if not isinstance(want, list):
            want = [want]
        if c['kind'] == 'number' or c['name'] in ('party-total', 'price'):
            nums = {int(x) for x in re.findall(r'\d+', text.replace(',', '').replace('.0', ''))}
            wanted = {int(float(str(w).replace(',', ''))) for w in want}
            if not (nums & wanted):
                reasons.append(f"{c['name']}: expected {want}")
        else:
            if not any(str(w).lower() in text for w in want):
                reasons.append(f"{c['name']}: expected one of {want}")
    return (not reasons), reasons

def main():
    lang = sys.argv[1] if len(sys.argv) > 1 else 'en'
    suite = {t['id']: t for t in json.load(open(f'/tmp/ghmerge2/validation3-{lang}.json'))['turns']}
    path = sys.argv[2] if len(sys.argv) > 2 else f'/tmp/ghmerge2/res-v3-{lang}.jsonl'
    recs = [json.loads(l) for l in open(path) if l.strip()]
    ok = 0; per = {}; fails = []
    for r in recs:
        t = suite.get(r['id'])
        if not t:
            continue
        good, why = check(r.get('reply') or '', t)
        c = t['class']; per.setdefault(c, [0, 0]); per[c][1] += 1
        if good:
            ok += 1; per[c][0] += 1
        else:
            fails.append((r['id'], (r.get('reply') or '')[:200], why))
    print('FRESH %s: %d/%d = %.1f%%' % (lang, ok, len(recs), 100.0 * ok / max(1, len(recs))))
    for c in sorted(per):
        print('   %-14s %d/%d' % (c, per[c][0], per[c][1]))
    for i, rep, why in fails:
        print('FAIL', i, json.dumps(why, ensure_ascii=False)[:150])
        print('   ', rep.replace('\n', ' '))

if __name__ == '__main__':
    main()
