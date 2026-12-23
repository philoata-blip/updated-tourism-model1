#!/usr/bin/env python3
"""The booking-basket regression suite: what an invoice is allowed to contain.

Every case drives the real turn pipeline in app.py (route, slots, basket, quote,
guard) with a scripted model, so a case fails on the code that talks to the
client, not on a model's mood. No key, no network.

    python3 verify_booking.py

The three cases from the wrong invoice of 15 Dec 2026: the client asked the price
of three activities, then said "عايز أحجز الباخرة" and gave 2 adults, and got an
invoice for the three activities instead of the cruise.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as A  # noqa: E402
from retrieve import norm as norm_key  # noqa: E402

ARABIC = re.compile(r'[\u0600-\u06FF]')

PASS = 0
FAIL = 0
SESSIONS = 0


class FakeModel:
    """Scripted stand-in for the endpoint. Records every call it is given."""

    def __init__(self, reply_ar='تمام، سجلت طلبك. تحب نكمل؟',
                 reply_en='Noted, I have your request. Shall we carry on?',
                 rewrite_ar=None, rewrite_en=None):
        self.reply_ar = reply_ar
        self.reply_en = reply_en
        self.rewrite_ar = rewrite_ar
        self.rewrite_en = rewrite_en
        self.calls = []

    def __call__(self, messages, timeout=90, retries=3):
        self.calls.append(messages)
        last = str(messages[-1].get('content', '')) if messages else ''
        last_user = ''
        for m in reversed(messages):
            if m.get('role') == 'user':
                last_user = m.get('content') or ''
                break
        arabic = len(ARABIC.findall(last_user)) >= 3
        if last.startswith('Your last reply asked more than one question'):
            if arabic and self.rewrite_ar:
                return self.rewrite_ar
            if not arabic and self.rewrite_en:
                return self.rewrite_en
            return self.reply_ar if arabic else self.reply_en
        return self.reply_ar if arabic else self.reply_en


def drive(turns, reply=None, rewrite=None):
    """Run the turns through app.respond with a fresh session."""
    global SESSIONS
    SESSIONS += 1
    model = FakeModel(reply_ar=reply, rewrite_ar=rewrite) if reply else FakeModel()
    A.call_model = model
    state = A.state_for('verify-session-%d' % SESSIONS)
    outs = [A.respond(state, m) for m in turns]
    return state, outs


def basket(state):
    return state.get('basket', state.get('items', []))


def questions(text):
    """app.count_questions when the build has it; a plain count on older builds."""
    fn = getattr(A, 'count_questions', None)
    return fn(text) if fn else len(re.findall(r'[?؟]', text or ''))


def asks(text):
    """app.detail_asks when the build has it: questions plus numbered detail asks."""
    fn = getattr(A, 'detail_asks', None)
    return fn(text) if fn else questions(text)


def invoice_of(out):
    inv = out.get('invoice')
    if not inv or not inv.get('lines'):
        return None
    return inv


def show(inv):
    if inv is None:
        return 'no invoice'
    ids = '+'.join(f"{l['id']}x{l['amount']}" for l in inv['lines'])
    return f"{ids} subtotal {inv['subtotal']} fee {inv['fee']} total {inv['total']}"


def check(name, turns, want_basket, want_invoice, want_questions=None, reply=None,
          want_has=None, want_lacks=None, rewrite=None):
    """want_basket: the basket after the last turn; want_invoice: (lines, subtotal, fee, total)."""
    global PASS, FAIL
    state, outs = drive(turns, reply, rewrite)
    got_basket = basket(state)
    inv = invoice_of(outs[-1])
    got = None if inv is None else (
        tuple((l['id'], l['amount']) for l in inv['lines']),
        inv['subtotal'], inv['fee'], inv['total'])
    ok = got_basket == want_basket and got == want_invoice
    if want_questions is not None:
        q = asks(outs[-1]['reply'])
        ok = ok and q <= want_questions
        q_note = f' asks {q}'
    else:
        q_note = ''
    for want in want_has or []:
        if want not in outs[-1]['reply']:
            ok = False
    for bad in want_lacks or []:
        if bad in outs[-1]['reply']:
            ok = False
    if outs[-1]['reply'].lstrip().startswith(('---', '***', '___', '#', '**تعديل', 'تعديل',
                                              'تصحيح', 'Correction', 'Edit')):
        ok = False
    print(f"  {name:52} basket {str(got_basket):44} {show(inv):46}{q_note}  "
          f"{'OK' if ok else 'WRONG'}")
    if ok:
        PASS += 1
    else:
        FAIL += 1
        print(f"      want basket {want_basket} invoice {want_invoice}")
    return outs


print('--- booking basket: what an invoice may contain ---')

check('the item named, then a bare party size',
      ['عايز أحجز الباخرة', '2 بالغين'],
      ['pkg_nile_cruise'],
      ((('pkg_nile_cruise', 19000),), 19000, 950, 19950))

check('the item named, plus a later add-on',
      ['عايز أحجز جولة الأهرامات وأبو الهول', 'وكمان نضيف متحف الأقصر', '2 بالغين'],
      ['giza', 'luxormuseum'],
      ((('giza', 900), ('luxormuseum', 700)), 1600, 100, 1700))

check('three price questions, then the cruise, then 2 adults',
      ['بكام القرية النوبية؟', 'وبكام رحلة المنطاد؟', 'وبكام متحف الأقصر؟',
       'عايز أحجز الباخرة', '2 بالغين'],
      ['pkg_nile_cruise'],
      ((('pkg_nile_cruise', 19000),), 19000, 950, 19950))

check('a question about an item never fills the basket',
      ['بكام القرية النوبية؟', '2 بالغين'],
      [],
      None)

check('the same, in English',
      ['How much is the Nubian village?', '2 adults'],
      [],
      None)

check('"book it" after one offer takes that offer',
      ['عايز أحجز جولة الأهرامات وأبو الهول', 'تمام احجزها', '2 بالغين'],
      ['giza'],
      ((('giza', 900),), 900, 100, 1000))

print()
print('--- one question at a time ---')

three = ('تمام، تم تسجيل الحجز لعدد 2 بالغين.\n'
         '1. عدد الأطفال وأعمارهم؟\n'
         '2. التاريخ اللي تحب تسافر فيه؟\n'
         '3. طريقة الدفع؟')
outs = check('a three-question reply is cut to one question',
             ['عايز أحجز الباخرة', '2 بالغين'],
             ['pkg_nile_cruise'],
             ((('pkg_nile_cruise', 19000),), 19000, 950, 19950),
             want_questions=1, reply=three)
print('      the client gets:', outs[-1]['reply'].replace('\n', ' / '))

wrong_total = 'تم تسجيل الحجز لعدد 2 بالغين.\nالإجمالي: 19000 جنيه.'
outs = check('a wrong total from the model becomes the order invoice',
             ['عايز أحجز الباخرة', '2 بالغين'],
             ['pkg_nile_cruise'],
             ((('pkg_nile_cruise', 19000),), 19000, 950, 19950),
             reply=wrong_total,
             want_has=['19950'],
             want_lacks=['فريق الحجوزات'])
print('      the client gets:', outs[-1]['reply'].replace('\n', ' / '))

numbered = ('تمام، تم تسجيل عدد 2 بالغين.\n'
            'يرجى تزويدي بالمعلومات التالية لإتمام الحجز:\n'
            '1. التاريخ المفضل للرحلة.\n'
            '2. عدد الأطفال وأعمارهم.\n'
            '3. طريقة الدفع.')
outs = check('a numbered three-detail ask is cut to one',
             ['عايز أحجز الباخرة', '2 بالغين'],
             ['pkg_nile_cruise'],
             ((('pkg_nile_cruise', 19000),), 19000, 950, 19950),
             want_questions=1, reply=numbered)
print('      the client gets:', outs[-1]['reply'].replace('\n', ' / '))

details_then_asks = ('أهلاً بك! رحلة كروز النيل من الأقصر لأسوان تجربة لا تُنسى.\n\n'
                     'إليك تفاصيل الباقة:\n'
                     '* **اسم الرحلة:** ٥ أيام كروز النيل من الأقصر لأسوان.\n'
                     '* **السعر:** 9500 جنيه للفرد.\n'
                     '* **الأطفال:** أقل من 12 سنة بنصف السعر.\n\n'
                     'لإتمام الحجز، يرجى تزويدي بالمعلومات التالية:\n'
                     '1. التاريخ المفضل للرحلة.\n'
                     '2. عدد الأفراد البالغين.\n'
                     '3. عدد الأطفال وأعمارهم.')
outs = check('a details list is kept, the asks are cut to one',
             ['عايز أحجز الباخرة'],
             ['pkg_nile_cruise'],
             None,
             want_questions=1, reply=details_then_asks,
             want_has=['9500'])
print('      the client gets:', outs[-1]['reply'].replace('\n', ' / '))

arabic_digits = ('أهلاً بك! اختيار ممتاز.\n\n'
                 '* **السعر:** ٩٥٠٠ جنيه مصري للفرد.\n\n'
                 '**لإتمام عملية الحجز، يرجى تزويدي بالمعلومات التالية:**\n'
                 '١. التاريخ المفضل لبدء الرحلة.\n'
                 '٢. عدد الأفراد البالغين.\n'
                 '٣. عدد الأطفال.\n\n'
                 'بمجرد تزويدي بهذه التفاصيل، سأقوم بمساعدتك في الخطوات التالية!')
outs = check('a lead-in, three asks, then a closing line that repeats it',
             ['عايز أحجز الباخرة'],
             ['pkg_nile_cruise'],
             None,
             want_questions=1, reply=arabic_digits,
             want_has=['٩٥٠٠'])
print('      the client gets:', outs[-1]['reply'].replace('\n', ' / '))

print()
print('--- no scaffolding in front of a reply ---')

three_asks = ('تمام، تم تسجيل الحجز لعدد 2 بالغين.\n'
              '1. عدد الأطفال وأعمارهم؟\n'
              '2. التاريخ اللي تحب تسافر فيه؟\n'
              '3. طريقة الدفع؟')
edited = ('---\n**تعديل:**\nتمام، تم تسجيل الحجز لعدد 2 بالغين.\n'
          '1. عدد الأطفال وأعمارهم؟')
outs = check('the rewrite comes back with --- and an edit word',
             ['عايز أحجز الباخرة', '2 بالغين'],
             ['pkg_nile_cruise'],
             ((('pkg_nile_cruise', 19000),), 19000, 950, 19950),
             want_questions=1, reply=three_asks, rewrite=edited,
             want_lacks=['تعديل', '---'])
print('      the client gets:', outs[-1]['reply'].replace('\n', ' / '))

own = '---\n**تعديل:** الرحلة ٩٥٠٠ جنيه للفرد. تحب نكمل؟'
outs = check('the model opens its own reply with a separator and an edit word',
             ['عايز أحجز الباخرة'],
             ['pkg_nile_cruise'],
             None, reply=own, want_lacks=['تعديل', '---'])
print('      the client gets:', outs[-1]['reply'].replace('\n', ' / '))

tagged = '[noshow] If the client does not show up, the tour counts as cancelled that day with no refund.'
outs = check('a reply that opens with the FACTS topic tag',
             ['what happens if I do not show up?'],
             [], None, reply=tagged, want_lacks=['[noshow]'])
print('      the client gets:', outs[-1]['reply'][:120])

print()
print('--- every bookable item, three shapes ---')

from pricing import Catalogue  # noqa: E402

CAT = Catalogue()
ITEMS = CAT.data['items']
ARABIC_KEY = re.compile(r'[\u0600-\u06FF]')


def usable_key(item):
    """The shortest key a client could actually type, Arabic first."""
    keys = [k for k in (item.get('keys') or []) if len(norm_key(k)) >= 4]
    if not keys:
        return None
    ar = [k for k in keys if ARABIC_KEY.search(k)]
    return sorted(ar or keys, key=len)[0]


def expect(ids):
    q = CAT.quote(ids, 2, [], 'ar')
    return (tuple((l['id'], l['amount']) for l in q['lines']), q['subtotal'], q['fee'], q['total'])


def observe(turns):
    state, outs = drive(turns)
    inv = invoice_of(outs[-1])
    got = None if inv is None else (
        tuple((l['id'], l['amount']) for l in inv['lines']),
        inv['subtotal'], inv['fee'], inv['total'])
    return basket(state), got


SWEEP = {}
NAMELESS = []
for shape in ('queries then a named booking', 'a named booking, then an add-on', 'a named booking, then a bare party size'):
    SWEEP[shape] = {'tested': 0, 'clean': 0, 'failures': []}

for i, target in enumerate(ITEMS):
    key = usable_key(target)
    if key is None:
        NAMELESS.append(target['id'])
        continue
    q1, q2 = ITEMS[(i + 1) % len(ITEMS)], ITEMS[(i + 2) % len(ITEMS)]
    pair = ITEMS[(i + 1) % len(ITEMS)]

    shapes = [
        ('queries then a named booking',
         ['بكام %s؟' % usable_key(q1), 'وبكام %s؟' % usable_key(q2),
          'عايز أحجز %s' % key, '2 بالغين'],
         expect([target['id']])),
        ('a named booking, then a bare party size',
         ['عايز أحجز %s' % key, '2 بالغين'],
         expect([target['id']])),
    ]
    if usable_key(pair) is not None:
        shapes.append((
            'a named booking, then an add-on',
            ['عايز أحجز %s' % key, 'وكمان نضيف %s' % usable_key(pair), '2 بالغين'],
            expect([target['id'], pair['id']])))

    for name, turns, want in shapes:
        SWEEP[name]['tested'] += 1
        got_basket, got_inv = observe(turns)
        if got_inv == want and got_basket == [l[0] for l in want[0]]:
            SWEEP[name]['clean'] += 1
        else:
            SWEEP[name]['failures'].append((target['id'], key, got_basket, got_inv, want))

for name, r in SWEEP.items():
    print(f"  {name:44} tested {r['tested']:3}  clean {r['clean']:3}  failed {len(r['failures'])}")
    for item_id, key, got_basket, got_inv, want in r['failures'][:6]:
        print(f"      {item_id:16} key {key!r:22} basket {got_basket}")
        print(f"      {'':16} got  {got_inv}")
        print(f"      {'':16} want {want}")
if NAMELESS:
    print('  items with no key a client could type:', NAMELESS)

total_fail = sum(len(r['failures']) for r in SWEEP.values())
FAIL += total_fail

print()
print(f'cases {PASS + FAIL}, failed {FAIL}')
sys.exit(0 if FAIL == 0 else 1)
