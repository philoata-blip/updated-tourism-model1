#!/usr/bin/env python3
"""Turn the client's message into the FACTS block the model gets for that turn.

The prompt carries the rules; the facts carry the catalogue rows and the answer
sheet entry that match what the client just said. That is what keeps the prompt
small enough to be cheap per message.

    python3 retrieve.py --message "بكام جولة الأهرامات؟" --lang ar
"""
import argparse
import json
import os
import re
import sys

from pricing import Catalogue

HERE = os.path.dirname(os.path.abspath(__file__))
SHEET_PATH = os.path.join(HERE, 'facts', 'answer-sheet.json')

STOP = set('what when where which your have does with from this that there they will can you the and for are was how much many about please need want'.split())
TASHKEEL = re.compile(r'[\u064B-\u0652\u0670]')
PRICE_COMPLAINT = re.compile(r'(غالي|غالية|مش معقول|expensive|too much|pricey|cher|coûteux|caro|teuer|дорого)', re.I)
CATEGORY = {
    'museum': ['museum', 'museums', 'متحف', 'متاحف', 'mat-haf', 'mathaf', 'musée', 'musée', 'museo', 'museum'],
    'pyramid': ['pyramid', 'pyramids', 'أهرامات', 'اهرامات', 'هرم', 'ahram', 'piramidi', 'pyramiden', 'пирамид'],
    'temple': ['temple', 'temples', 'معبد', 'معابد', 'ma3bad', 'tempio', 'tempel', 'храм'],
    'cruise': ['cruise', 'dinner cruise', 'كريوز', 'كروز', 'croisière', 'kreuzfahrt', 'круиз'],
    'diving': ['diving', 'dive', 'scuba', 'غطس', 'دايفينج', 'plongée', 'tauchen', 'дайвинг'],
    'package': ['package', 'packages', 'programme', 'program', 'باكدج', 'برنامج', 'forfait', 'paket', 'пакет'],
}


def norm(text):
    text = TASHKEEL.sub('', text or '')
    text = text.translate(str.maketrans('أإآٱىة','اااايه'))
    return text.lower()


def load_sheet(path=SHEET_PATH):
    return json.load(open(path, encoding='utf-8'))['topics']


def score_items(message, cat):
    msg = norm(message)
    scored = {}
    for item in cat.data['items']:
        score = 0
        for key in item.get('keys') or []:
            k = norm(key)
            if len(k) >= 3 and k in msg:
                score = max(score, len(k))
        for name in item['names'].values():
            for word in norm(name).replace('&', ' ').split():
                if len(word) >= 5 and word in msg:
                    score = max(score, len(word))
        if score:
            scored[item['id']] = score
    return scored


def category_items(message, cat):
    msg = norm(message)
    wanted = set()
    for cat_name, words in CATEGORY.items():
        if any(norm(w) in msg for w in words):
            for item in cat.data['items']:
                names = ' '.join(norm(v) for v in item['names'].values())
                if any(norm(w) in names for w in words) or (cat_name == 'package' and item['type'] == 'package'):
                    wanted.add(item['id'])
    return wanted


def city_items(message, cat):
    msg = norm(message)
    cities = {'cairo': ['cairo', 'giza', 'القاهرة', 'الجيزة', '2ahera', 'qahera', 'kairo'],
              'luxor': ['luxor', 'الاقصر', 'o2sor', 'luksor', 'louqsor'],
              'aswan': ['aswan', 'اسوان', 'assuan'],
              'alex': ['alexandria', 'الاسكندرية', 'eskendereya', 'alexandrie'],
              'hurghada': ['hurghada', 'الغردقة', 'ghardaka', 'ghar4ada']}
    for city, words in cities.items():
        if any(norm(w) in msg for w in words):
            return [i['id'] for i in cat.data['items'] if i.get('city') == city]
    return []


# A three- to five-letter Latin key ('vat', 'iva', 'taxe', 'mwst') is a whole word:
# matched as a fragment it attaches a policy answer to an unrelated question.
ASCII_SHORT = re.compile(r'^[a-z0-9]+$')


def _word_hit(key, text):
    """The key starts a word in the message, so it cannot match inside one.

    A prefix still counts: 'ill' in "illness", 'hotel' in "hotels", 'tax' in "taxes".
    What stops matching is the fragment: 'iva' inside "Privatführer", 'age' inside
    "package", 'ill' inside "will".
    """
    pattern = r'(?<![\w\u0600-\u06FF])' + re.escape(key)
    return re.search(pattern, text) is not None


def retrieve(message, lang='en', cat=None, max_items=10):
    cat = cat or Catalogue()
    sheet = load_sheet()
    scored = score_items(message, cat)
    extra = category_items(message, cat)
    for item_id in extra:
        scored.setdefault(item_id, 4)
    if not scored:
        for item_id in city_items(message, cat)[:max_items]:
            scored[item_id] = 1
    ranked = sorted(scored.items(), key=lambda kv: -kv[1])
    ids = [i for i, _ in ranked[:max_items]]

    rows = cat.price_rows(ids, lang)
    msg = norm(message)
    answers = []
    for topic in sheet:
        keys = []
        for v in (topic.get('keys') or {}).values():
            keys.extend(v or [])
        def _hit(k):
            k = norm(k).strip()
            if len(k) < 3:
                return False
            # A short Latin key is a word, not a fragment. The Italian VAT key 'iva'
            # matched inside the German item name "Privatführer", so a price question
            # for the guide carried the tax line and the model answered with it
            # instead of the 350 EGP row (measured 1 Jan, German guide price).
            if len(k) <= 5 and ASCII_SHORT.match(k):
                return _word_hit(k, msg)
            if k in msg:
                return True
            words = [w for w in k.split() if len(w) >= 3]
            return bool(words) and all(
                _word_hit(w, msg) if len(w) <= 5 and ASCII_SHORT.match(w) else w in msg
                for w in words)
        hit_len = max([len(norm(k)) for k in keys if _hit(k)] or [0])
        matched = hit_len > 0
        if not matched:
            # fallback: two content words of the message appear in this topic's own answer
            say = topic['say']
            answer_text = norm(say.get(lang) or say.get('en') or '')
            words = [w for w in re.findall(r'[\w\u0600-\u06FF]{4,}', msg)
                     if w not in STOP and w in answer_text]
            strong = [w for w in set(words) if len(w) >= 6]
            matched = len(strong) >= 1 or len(set(words)) >= 2
            if matched and not hit_len:
                hit_len = 4 + 2 * len(strong) + len(set(words))
        if matched:
            say = topic['say']
            text = say.get(lang) or say.get('en') or ''
            if text:
                answers.append((hit_len, topic['id'], text))

    # strongest key first: a pickup question was matching nine topics with the insurance
    # answer at the top because the sheet order decided, not the match
    answers.sort(key=lambda a: -a[0])
    answers = [(t, x) for _, t, x in answers]

    lines = ['FACTS (catalogue rows for this turn; prices are EGP per person)']
    lines += rows or ['- no catalogue row matched this message']
    if answers:
        lines.append('')
        lines.append('COMPANY ANSWERS (the sheet answer for this topic; translate it, do not extend it)')
        for topic_id, text in answers:
            lines.append(f'[{topic_id}] {text}')
    if PRICE_COMPLAINT.search(message or ''):
        cheapest = sorted((i for i in cat.data['items'] if i['kind'] == 'activity'),
                          key=lambda i: i['price_egp'])[:3]
        lines.append('')
        lines.append('CHEAPER OPTIONS (name one of these with its price when the client objects to the price)')
        for item in cheapest:
            nm = item['names'].get(lang) or item['names']['en']
            lines.append(f"- {item['id']} | {nm} | {int(item['price_egp'])} EGP pp")

    return {'text': '\n'.join(lines), 'items': ids,
            'topics': [t for t, _ in answers]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--message', required=True)
    ap.add_argument('--lang', default='en')
    ap.add_argument('--max-items', type=int, default=10)
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    out = retrieve(args.message, args.lang, max_items=args.max_items)
    print(json.dumps(out, ensure_ascii=False, indent=1) if args.json else out['text'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
