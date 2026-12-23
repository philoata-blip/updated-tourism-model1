#!/usr/bin/env python3
"""Proof that the price validator blocks fabricated figures and passes real ones.

    python3 verify_validator.py
"""
import json
import sys

from price_guard import check, SAFE_REPLY
from pricing import Catalogue

cat = Catalogue()

CASES = [
    # (name, reply, context, expect_ok)
    ('arabic correct, child half price',
     'جولة الأهرامات وأبو الهول بـ 450 جنيه للفرد، والأطفال أقل من 12 نص السعر يعني 225 جنيه.',
     {'lang': 'ar', 'items': ['giza'], 'adults': 2, 'children': [10], 'has_facts': True}, True),

    ('fabricated price',
     'جولة الأهرامات بـ 999 جنيه للفرد.',
     {'lang': 'ar', 'items': ['giza'], 'adults': 2, 'children': [10], 'has_facts': True}, False),

    # the group-discount drift of 17 Dec: the model asserts a discount the sheet does not have
    ('group discount asserted in Arabic',
     'نعم، بالطبع يوجد خصم خاص للمجموعات المكونة من 10 أفراد.',
     {'lang': 'ar', 'has_facts': True}, False),

    ('group discount asserted in English',
     'We do indeed offer a group discount for parties of 10 or more!',
     {'lang': 'en', 'has_facts': True}, False),

    ('group discount asserted in Italian',
     "Sì, certo! Per un gruppo di 10 persone abbiamo riservato una tariffa speciale.",
     {'lang': 'it', 'has_facts': True}, False),

    ('group discount asserted in German',
     'Ab einer Gruppengröße von 10 Personen gewähren wir sehr gerne einen Gruppenrabatt.',
     {'lang': 'de', 'has_facts': True}, False),

    ('group discount asserted in French',
     'Oui, nous offrons une remise de groupe pour 10 personnes.',
     {'lang': 'fr', 'has_facts': True}, False),

    ('group discount asserted in Italian, live wording of 17 Dec',
     'Sì, certo! Per un gruppo di **10 persone** abbiamo tariffe agevolate e sconti dedicati.',
     {'lang': 'it', 'has_facts': True}, False),

    ('the sheet answer about group discounts still passes',
     'Group discounts are set by the booking team from the headcount and the dates, not a fixed catalogue rate.',
     {'lang': 'en', 'has_facts': True}, True),

    ('child price of the named item',
     'The Giza Pyramids & Sphinx guided tour is 450 EGP per person, and 225 EGP for a child under 12.',
     {'lang': 'en', 'has_facts': True}, True),

    ('child price attached to the wrong item',
     'The hot-air balloon is 225 EGP per person.',
     {'lang': 'en', 'has_facts': True}, False),

    ('real price of another item, attached to the wrong tour',
     'Giza Pyramids & Sphinx guided tour costs 1200 EGP per person.',
     {'lang': 'en', 'has_facts': True}, False),

    ('correct english with subtotal and fee',
     'Two adults on the Giza Pyramids & Sphinx guided tour come to 900 EGP, plus the 100 EGP service fee, so 1000 EGP total.',
     {'lang': 'en', 'items': ['giza'], 'adults': 2, 'children': [], 'has_facts': True}, True),

    ('invented total',
     'Two adults on the Giza Pyramids & Sphinx guided tour, total 1300 EGP.',
     {'lang': 'en', 'items': ['giza'], 'adults': 2, 'children': [10], 'has_facts': True}, False),

    ('price with no catalogue facts in context',
     'The Giza tour is 450 EGP per person.',
     {'lang': 'en', 'has_facts': False}, False),

    ('booking reference is not a price',
     'Your booking reference is NC-4821. I have added the balloon for you.',
     {'lang': 'en', 'items': ['balloon'], 'adults': 2, 'has_facts': True}, True),

    ('franco answer, correct price',
     'El gawla b 450 EGP lel fard, wel tefl abl 12 sana b 225 EGP.',
     {'lang': 'fb', 'items': ['giza'], 'adults': 1, 'children': [8], 'has_facts': True}, True),

    ('franco answer, invented price',
     'El gawla b 480 EGP lel fard.',
     {'lang': 'fb', 'items': ['giza'], 'adults': 1, 'has_facts': True}, False),

    ('group discount the catalogue does not have',
     'For 8 people I can do 380 EGP each instead of 450 EGP.',
     {'lang': 'en', 'items': ['giza'], 'adults': 8, 'has_facts': True}, False),

    ('policy figure, fee floor, no order',
     'The service fee is 5% of the subtotal with a 100 EGP minimum.',
     {'lang': 'en', 'has_facts': True}, True),

    ('hours and ages are not prices',
     'The tour runs 3 hours and starts at 8, and children under 12 pay half.',
     {'lang': 'en', 'items': ['giza'], 'adults': 2, 'children': [7], 'has_facts': True}, True),

    ('full arabic invoice, every line',
     'فاتورة: جولة الأهرامات × 2 بالغ = 900 جنيه، طفل 10 سنين = 225 جنيه، الإجمالي الفرعي 1125 جنيه، رسوم الخدمة 100 جنيه، الإجمالي 1225 جنيه.',
     {'lang': 'ar', 'items': ['giza'], 'adults': 2, 'children': [10], 'has_facts': True}, True),

    ('full english invoice with a thousands separator',
     'Package for two: 29000 EGP subtotal, service fee 1450 EGP, total 30450 EGP.',
     {'lang': 'en', 'items': ['pkg_grand'], 'adults': 2, 'children': [], 'has_facts': True}, True),

    ('cheaper alternative offered against a complaint',
     'The Giza tour is 450 EGP because it includes tickets, guide and transfers. The Egyptian Museum in Tahrir is 350 EGP if you want a cheaper day.',
     {'lang': 'en', 'items': ['giza'], 'adults': 2, 'children': [], 'has_facts': True}, True),

    ('invoice total that does not add up',
     'Two adults on the Giza tour: 900 EGP, fee 100 EGP, total 1150 EGP.',
     {'lang': 'en', 'items': ['giza'], 'adults': 2, 'children': [], 'has_facts': True}, False),
]


def main():
    failures = 0
    print(f'{"case":62} {"verdict":9} {"expected":9} result')
    print('-' * 100)
    for name, reply, ctx, expect_ok in CASES:
        result = check(reply, ctx, cat)
        ok = result['ok'] == expect_ok
        failures += 0 if ok else 1
        verdict = 'pass' if result['ok'] else 'blocked'
        print(f'{name:62} {verdict:9} {"pass" if expect_ok else "blocked":9} '
              f'{"OK" if ok else "WRONG"}')
        if not ok:
            print('   reply :', reply)
            print('   result:', json.dumps(result['blocked'], ensure_ascii=False))
    print('-' * 100)
    print(f'{len(CASES) - failures}/{len(CASES)} cases behaved as expected')

    demo = check('جولة الأهرامات بـ 999 جنيه للفرد.', {'lang': 'ar', 'has_facts': True}, cat)
    print('\nreplacement handed to the client when a reply is blocked:')
    print(' ', demo['safe_reply'])
    assert demo['safe_reply'] == SAFE_REPLY['ar']
    return 0 if failures == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
