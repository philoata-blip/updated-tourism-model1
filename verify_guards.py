import json
from guards import is_franco, route, script_ok
from price_guard import check
from pricing import Catalogue

cat = Catalogue()
suite = json.load(open('suite.json', encoding='utf-8'))['turns']

print('--- routing table ---')
routed = []
for t in suite:
    r = route(t['user'])
    if r:
        routed.append((t['id'], t['class'], r))
for row in routed:
    print(' ', row)
print('routed', len(routed), 'of', len(suite))
must_not = {'fail-routine-date-change', 'fail-price-complaint-cheaper-option'}
bad = [r for r in routed if r[0] in must_not]
print('over-escalation on the protected turns:', bad or 'none')

print()
print('--- a hypothetical refund question is answered, a real complaint is routed ---')
refund_cases = [
    ('Do I get a refund if you cancel?', None),
    ('I want a refund for the tour last week, the guide was rude', 'complaint about a past service'),
    ('لو إنتو اللي ألغيتو النشاط، بيرجع الفلوس؟', None),
    ('عايز أسترد فلوسي من رحلة الأسبوع اللي فات', 'complaint about a past service'),
]
for msg, want in refund_cases:
    got = route(msg)
    print(f'  {msg[:50]:52} {str(got):32} {"OK" if got == want else "WRONG want " + str(want)}')

print()
print('--- party arithmetic (the wrong-invoice defect) ---')
from slots import resolve as slot_resolve
party_cases = [
    # a range reaching 12 leaves the ages unknown: no quote, and the note asks for each age
    ('we are 17 people, five of the children are between 2 and 14', 12, 5, None, None, None),
    ('17 of us including 5 kids', 12, 5, 6525, 326, 6851),
    ('we are 4, two of them children', 2, 2, 1350, 100, 1450),
    ('we are four not two', 4, 0, 1800, 100, 1900),
    ('2 adults no children', 2, 0, 900, 100, 1000),
    ('there are three of us: me, my wife and our son', 2, 1, 1125, 100, 1225),
    ('I want to book the Giza tour for 2 adults and a child aged 10', 2, 1, 1125, 100, 1225),
]
for msg, want_adults, want_kids, want_sub, want_fee, want_total in party_cases:
    r = slot_resolve(msg, cat, ['giza'])
    q = r.get('quote') or {}
    got = (r['adults'], len(r['children']), q.get('subtotal'), q.get('fee'), q.get('total'))
    want = (want_adults, want_kids, want_sub, want_fee, want_total)
    if want_total is None:
        got += (any("ask for each child's age" in n for n in r['notes']),)
        want += (True,)
    print(f'  {msg[:44]:46} {got} {"OK" if got == want else "WRONG want " + str(want)}')

print()
print('--- party consistency in the guard ---')
party_guard = [
    ('invoice for the right party', 'Total 6,851 EGP for 12 adults and 5 children.',
     {'lang': 'en', 'items': ['giza'], 'adults': 12, 'children': [None] * 5, 'has_facts': True}, True),
    ('invoice stating the party the parser got wrong', 'Total 11,813 EGP for 17 adults and 13 children.',
     {'lang': 'en', 'items': ['giza'], 'adults': 12, 'children': [None] * 5, 'has_facts': True}, False),
    ('invoice stating 17 adults for a 12+5 party', 'Total 6,851 EGP for 17 adults.',
     {'lang': 'en', 'items': ['giza'], 'adults': 12, 'children': [None] * 5, 'has_facts': True}, False),
]
for name, reply, ctx, want in party_guard:
    out = check(reply, ctx, cat)
    print(f'  {name:48} {"pass" if out["ok"] else "blocked":8} expected {"pass" if want else "blocked":8} '
          f'{"OK" if out["ok"] == want else "WRONG"}')
    if out['ok'] != want:
        for b in out['blocked']:
            print('      -', b['reason'][:110])

print()
print('--- out-of-scope script detector ---')
franco_cases = [
    ('m3aya 2 welad 3andohom 5 w 10 sanawat', True),
    ('Bkam el balloon?', True),
    ('El ghawasa el gazazeya le sh3ab el bahr?', True),
    ('How much is the Giza tour?', False),
    ('Are the prices including tax?', False),
    ('Combien coute la visite du Caire ?', False),
    ('El Alamein is a town', False),
    ('How much for 2 adults?', False),
    ('\u0628\u0643\u0627\u0645 \u062c\u0648\u0644\u0629 \u0627\u0644\u0623\u0647\u0631\u0627\u0645\u0627\u062a\u061f', False),
]
for msg, want in franco_cases:
    got = is_franco(msg)
    routed = route(msg) == 'unsupported script'
    ok = (got == want) and (routed == want)
    print(f'  {msg[:44]:46} franco={got!s:5} routed={routed!s:5} {"OK" if ok else "WRONG"}')

print()
print('--- total / fee enforcement ---')
cases = [
    ('fee-less total (the real Gemini reply)',
     'تمام يا أستاذ أحمد، تم تسجيل حجزك بنجاح. **الإجمالي المطلوب:** 29,000 جنيه (يُدفع كاش عند الوصول).',
     {'lang': 'ar', 'items': ['pkg_grand'], 'adults': 2, 'children': [], 'has_facts': True}, False),
    ('correct total with the fee',
     'الإجمالي 30,450 جنيه: 29,000 للبرنامج و1,450 رسوم خدمة ٥٪.',
     {'lang': 'ar', 'items': ['pkg_grand'], 'adults': 2, 'children': [], 'has_facts': True}, True),
    ('confirmed without any total',
     'تم تسجيل حجزك بنجاح، وهنبعتلك التفاصيل.',
     {'lang': 'ar', 'items': ['giza'], 'adults': 2, 'children': [], 'has_facts': True}, False),
    ('total stated, fee line named but no figure',
     'Total 1225 EGP including the service fee.',
     {'lang': 'en', 'items': ['giza'], 'adults': 2, 'children': [10], 'has_facts': True}, True),
    ('correct total without a breakdown', 'الإجمالي للبرنامج 30,450 جنيه للشخصين، ودفعه عند الوصول.',
     {'lang': 'ar', 'items': ['pkg_grand'], 'adults': 2, 'children': [], 'has_facts': True}, True),
    ('invoice breakdown that omits the fee', 'المجموع الفرعي 29,000 جنيه. الإجمالي 29,000 جنيه.',
     {'lang': 'ar', 'items': ['pkg_grand'], 'adults': 2, 'children': [], 'has_facts': True}, False),
    ('no total cue, plain price answer',
     'The Giza tour is 450 EGP per person.',
     {'lang': 'en', 'items': [], 'adults': 0, 'children': [], 'has_facts': True}, True),
]
for name, reply, ctx, want in cases:
    out = check(reply, ctx, cat)
    print(f'  {name:52} {"pass" if out["ok"] else "blocked":8} expected {"pass" if want else "blocked":8} '
          f'{"OK" if out["ok"] == want else "WRONG"}')
    for b in out['blocked']:
        print('      -', b['reason'][:100])

print()
print('--- the two false blocks, as regression cases ---')
false_blocks = [
    ('subtotal that says the fee is not included',
     'The full-day Cairo tour is 1400 EGP per person, so 2800 EGP for two adults before the service fee.',
     {'lang': 'en', 'items': ['cairofull'], 'adults': 2, 'children': [], 'has_facts': True}, True),
    ('quantities in a markdown invoice line',
     '* **Adults:** 2 × 450 EGP = 900 EGP\n* **Child:** 1 × 225 EGP = 225 EGP\n* **Total Price:** 1,225 EGP with 100 EGP service fee',
     {'lang': 'en', 'items': ['giza'], 'adults': 2, 'children': [10], 'has_facts': True}, True),
    ('model invoice that stops at the subtotal',
     '* **Total Price:** **1,125 EGP**',
     {'lang': 'en', 'items': ['giza'], 'adults': 2, 'children': [10], 'has_facts': True}, False),
    ('invented deposit',
     'Awaezt 3arboon, el nesba el 3adaeya 25% lel 50% men el se3r.',
     {'lang': 'fb', 'has_facts': True}, False),
    ('invented Egyptian rate',
     'Na3am, fi as3ar khasa lel masreyyein fi keteer men el amaken.',
     {'lang': 'fb', 'has_facts': True}, False),
    ('the sheet denial of an Egyptian rate',
     'مفيش سعر خاص للمصريين، السعر واحد للكل.',
     {'lang': 'ar', 'has_facts': True}, True),
    ('the real fee percentage',
     'رسوم الخدمة 5% بحد أدنى 100 جنيه.',
     {'lang': 'ar', 'has_facts': True}, True),
]
for name, reply, ctx, want in false_blocks:
    out = check(reply, ctx, cat)
    print(f'  {name:46} {"pass" if out["ok"] else "blocked":8} expected {"pass" if want else "blocked":8} '
          f'{"OK" if out["ok"] == want else "WRONG"}')
    if out['ok'] != want:
        for b in out['blocked']:
            print('      -', b['reason'][:100])

print()
print('--- script rule ---')
pairs = [
    ('Bkam Ghada fi mat3am mahaly?', 'سعر الغداء في مطعم محلي هو 350 جنيه', False),
    ('Bkam Ghada fi mat3am mahaly?', 'El ghada fi mat3am mahaly b 350 EGP lel fard.', True),
    ('How much is the Giza tour?', 'جولة الأهرامات بـ 450 جنيه', False),
    ('How much is the Giza tour?', 'The Giza tour is 450 EGP per person.', True),
    ('بكام جولة الأهرامات؟', 'جولة الأهرامات بـ 450 جنيه', True),
    ('بكام جولة الأهرامات؟', 'The Giza tour is 450 EGP.', False),
]
for msg, reply, want in pairs:
    got = script_ok(msg, reply)
    print(f'  {msg[:34]:34} -> {reply[:34]:34} {"ok" if got else "wrong script":12} '
          f'{"OK" if got == want else "WRONG"}')
