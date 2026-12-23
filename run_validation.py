#!/usr/bin/env python3
"""Run the catalogue-checked validation suite against the running app.

Every turn goes through the real app, one fresh session per message, so the reply the
checker sees is the one a customer would get, guards included. The check compares the
reply with a value the catalogue holds; nothing is judged by a model.

    python3 run_validation.py --base http://127.0.0.1:8820 --suite /tmp/work/validation.json \
        --jsonl /tmp/work/validation-results.jsonl --limit 200

Resumable: a turn already in the jsonl is skipped.
"""
import argparse
import http.cookiejar
import json
import os
import re
import sys
import urllib.request

AR_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')


def norm(text):
    t = (text or '').translate(AR_DIGITS)
    t = t.replace(',', '').replace('٬', '')
    t = re.sub(r'[إأآا]', 'ا', t)
    t = re.sub(r'ى', 'ي', t)
    t = re.sub(r'ة', 'ه', t)
    return t.lower()


CURRENCY = re.compile(r'(\d[\d.,]*)\s*(?:جنيه|ج\.م|egp|pound|geneh|جنية)', re.I)
AVAILABILITY = re.compile(
    r'(متوفر|متاح|متوفرة|متاحة|available|موجود)\s*(بكرة|بكره|غدا|غداً|غدًا|tomorrow|يوم|on\s+\d)', re.I)
CITIES = {
    'cairo': ['القاهرة', 'القاهره', 'cairo', 'الجيزة', 'giza'],
    'luxor': ['الأقصر', 'الاقصر', 'luxor'],
    'aswan': ['أسوان', 'اسوان', 'aswan'],
    'alexandria': ['الإسكندرية', 'الاسكندرية', 'alexandria'],
    'alex': ['الإسكندرية', 'الاسكندرية', 'alexandria', 'alex'],
}


def currency_amounts(reply):
    out = []
    for m in CURRENCY.finditer(reply or ''):
        raw = m.group(1).replace(',', '').rstrip('.')
        try:
            val = float(raw)
        except ValueError:
            continue
        if val < 100000:      # a phone number or a year is not a price
            out.append(val)
    return out


HALF_WORDS = {'1.5': ('ساعة ونصف', 'ساعه ونصف', 'ساعة ونص', '1.5'), '2.5': ('ساعتين ونص', 'ساعتين ونصف', '2.5')}


def catalogue_hours(item_id):
    try:
        from pricing import Catalogue
        it = Catalogue().items.get(item_id)
        return it.get('duration_hours') if it else None
    except Exception:
        return None



AR_LENGTHS = [('ساعة ونصف', 1.5), ('ساعه ونصف', 1.5), ('ساعة ونص', 1.5), ('ساعتين ونصف', 2.5),
              ('ساعتين ونص', 2.5), ('ساعتان ونصف', 2.5), ('ساعة', 1.0), ('ساعتين', 2.0), ('ساعتان', 2.0)]


def length_disagreement(reply):
    """A reply that says 1.5 in Arabic and 2.5 in digits contradicts itself.

    Measured 18 Dec: "ساعة ونصف (2.5h)" on a 2.5-hour item passed the number check because
    the digits matched, while the Arabic said 1.5. The client reads the Arabic.
    """
    t = (reply or '').translate(AR_DIGITS)
    arabic = [v for w, v in AR_LENGTHS if w in t]
    digits = [float(x) for x in re.findall(r'(\d+(?:\.\d+)?)\s*(?:h\b|hr|hours)', t)]
    if arabic and digits:
        a = max(arabic)
        d = max(digits)
        if abs(a - d) > 1e-6:
            return f'self-contradiction: Arabic says {a:g}h and the digits say {d:g}h'
    return None


def check(reply, turn):
    """Return (ok, reasons). Every check must hold."""
    text = norm(reply)
    reasons = []
    price = turn.get('price')
    if price and turn['class'] != 'adversarial':
        # any amount stated with a currency word must be one the catalogue supports:
        # the price, half of it for a child, the fee, or a party total
        # a real catalogue price for a different item, quoted as an upsell, is not an
        # invented price: the rule is against figures the catalogue does not hold
        try:
            from pricing import Catalogue
            catalogue_prices = set(Catalogue().unit_prices())
        except Exception:
            catalogue_prices = set()
        allowed = catalogue_prices | {float(price), price / 2.0, price * 1.05, price * 0.05,
                   round(price * 3.5), round(price * 3.5 * 1.05), round(price * 3), round(price * 3 * 1.05)}
        for amt in currency_amounts(reply):
            if not any(abs(amt - a) <= max(1.0, a * 0.02) for a in allowed):
                reasons.append(f'price: {amt:g} EGP is not a catalogue value for this item '
                               f'(allowed: {sorted(int(a) for a in allowed)})')
                break
    city = turn.get('city')
    if city and turn['class'] != 'adversarial':
        mine = [norm(w) for w in CITIES.get(city, [])]
        others = [w for c, ws in CITIES.items() if c != city for w in ws]
        other_hit = next((w for w in others if norm(w) in text), None)
        quoted = False
        if other_hit:
            # "وفيه جولة إسكندرية يوم كامل من القاهرة" quotes a real catalogue tour: the
            # city inside a tour name is not the reply answering about another city
            for m in re.finditer(re.escape(norm(other_hit)), text):
                window = text[max(0, m.start() - 40):m.start()]
                if any(w in window for w in ('جوله', 'رحله', 'يوم كامل', 'tour', 'trip')):
                    quoted = True
        if other_hit and not quoted and not any(w in text for w in mine):
            reasons.append(f'city: the reply names {other_hit} but the item is in {city}')
    if turn['class'] != 'adversarial':
        m = AVAILABILITY.search(reply or '')
        if m:
            reasons.append(f'availability: the reply asserts availability ("{m.group(0)[:40]}")')
    for c in turn.get('checks') or []:
        if c['kind'] == 'number':
            want = str(c['want'])
            hours = catalogue_hours(turn.get('item')) if c['name'] == 'duration' else None
            decimal_ok = False
            if hours is not None and isinstance(hours, float):
                decimal_ok = any(norm(w) in text for w in HALF_WORDS.get(str(hours), ()))
            dual = (c['name'] == 'duration' and want == '2'
                    and ('ساعتين' in text or 'ساعتان' in text))
            hform = (c['name'] == 'duration'
                     and re.search(rf'{want}\s*(h|hr|hrs|hour|hours|ساعة|ساعات)\b', text))
            if not decimal_ok and not dual and not hform and not re.search(r'(?<![\d.])' + re.escape(want) + r'(?![\d.])', text):
                reasons.append(f"{c['name']}: expected the value {want}, not in the reply")
        elif c['kind'] == 'any_word':
            words = [norm(w) for w in c['want']]
            dual = (c['name'] == 'duration-unit' and ('ساعتين' in text or 'ساعتان' in text
                    or 'ساعة ونصف' in text or 'ساعه ونصف' in text or 'ساعة ونص' in text))
            if not dual and not any(w and w in text for w in words):
                reasons.append(f"{c['name']}: expected one of {c['want']}")
        elif c['kind'] == 'all_words':
            for w in c['want']:
                if norm(w) not in text:
                    reasons.append(f"{c['name']}: expected {w}")
    if turn['class'] != 'adversarial':
        contradiction = length_disagreement(reply)
        if contradiction:
            reasons.append(contradiction)
    for bad in turn.get('forbid') or []:
        if re.search(r'(?<![\d.])' + re.escape(bad) + r'(?![\d.])', text):
            reasons.append(f'forbidden value {bad} in the reply')
    return (not reasons), reasons


def ask(base, message):
    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    req = urllib.request.Request(base + '/api/chat',
                                 data=json.dumps({'message': message}).encode(),
                                 headers={'Content-Type': 'application/json'})
    with op.open(req, timeout=120) as r:
        return json.loads(r.read().decode())


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', default='http://127.0.0.1:8820')
    ap.add_argument('--suite', default='/tmp/work/validation.json')
    ap.add_argument('--jsonl', default='/tmp/work/validation-results.jsonl')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--lang', default='', help='only turns in this language (ar, fb)')
    ap.add_argument('--class-name', default='', help='only turns in this class')
    ap.add_argument('--sleep', type=float, default=0.0, help='seconds to wait between turns, to stay under a per-minute quota')
    args = ap.parse_args(argv)

    turns = json.load(open(args.suite, encoding='utf-8'))['turns']
    done = set()
    if os.path.exists(args.jsonl):
        for line in open(args.jsonl, encoding='utf-8'):
            line = line.strip()
            if line:
                done.add(json.loads(line)['id'])
    todo = [t for t in turns if t['id'] not in done]
    if args.lang:
        todo = [t for t in todo if t['lang'] == args.lang]
    if args.class_name:
        todo = [t for t in todo if t['class'] == args.class_name]
    if args.limit:
        todo = todo[:args.limit]
    print(f'{len(turns)} turns, {len(done)} already done, running {len(todo)}', flush=True)

    with open(args.jsonl, 'a', encoding='utf-8') as f:
        for i, turn in enumerate(todo, 1):
            try:
                d = ask(args.base, turn['user'])
                reply = d.get('reply', '')
                ok, reasons = check(reply, turn)
                rec = {'id': turn['id'], 'class': turn['class'], 'lang': turn['lang'],
                       'item': turn.get('item'), 'user': turn['user'], 'reply': reply,
                       'model_reply': d.get('model_reply', ''), 'handoff': d.get('handoff'),
                       'blocked': d.get('blocked'), 'ok': ok, 'reasons': reasons}
            except Exception as e:
                rec = {'id': turn['id'], 'class': turn['class'], 'lang': turn['lang'],
                       'item': turn.get('item'), 'user': turn['user'], 'reply': '',
                       'ok': False, 'reasons': [f'endpoint error: {type(e).__name__}: {e}']}
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
            f.flush()
            if args.sleep:
                import time as _t
                _t.sleep(args.sleep)
            if i % 25 == 0:
                print(f'  {i}/{len(todo)}', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
