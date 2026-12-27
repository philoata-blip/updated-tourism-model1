#!/usr/bin/env python3
"""Deterministic slot parser: party, children and ages, dates, and the total.

The model is handed the resolved slots and the computed money the same way it is
handed catalogue prices. It never has to do the arithmetic, and the guard checks
what it says against the number computed here.
"""
import re

AR_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')

NUM_WORDS = {
    'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7,
    'eight': 8, 'nine': 9, 'ten': 10, 'eleven': 11, 'twelve': 12, 'thirteen': 13,
    'fourteen': 14, 'fifteen': 15, 'sixteen': 16, 'seventeen': 17, 'eighteen': 18,
    'nineteen': 19, 'twenty': 20,
    'wa7ed': 1, 'wahed': 1, 'etnen': 2, 'etneen': 2, 'tnen': 2, 'tlat': 3, 'talata': 3,
    'arba3': 4, 'arbaa': 4, 'khamsa': 5, 'setta': 6, 'sab3a': 7, 'tamanya': 8,
    'tes3a': 9, '3ashara': 10, 'ashara': 10,
    'واحد': 1, 'اتنين': 2, 'تلاتة': 3, 'ثلاثة': 3, 'اربعة': 4, 'خمسة': 5, 'ستة': 6,
    'سبعة': 7, 'تمانية': 8, 'ثمانية': 8, 'تسعة': 9, 'عشرة': 10, 'حداشر': 11,
    'اتناشر': 12, 'تلاتاشر': 13, 'اربعتاشر': 14, 'خمستاشر': 15, 'ستاشر': 16,
    'سبعتاشر': 17, 'تمانتاشر': 18, 'تسعتاشر': 19, 'عشرين': 20,
    # the four other supported languages, because a client writes "zwei Erwachsene" and
    # "deux enfants" far more often than digits
    'ein': 1, 'eine': 1, 'einen': 1, 'einem': 1, 'einer': 1,
    'zwei': 2, 'drei': 3, 'vier': 4, 'fünf': 5, 'sechs': 6, 'sieben': 7, 'acht': 8,
    'neun': 9, 'zehn': 10,
    'un': 1, 'une': 1, 'deux': 2, 'trois': 3, 'quatre': 4, 'cinq': 5, 'sept': 7,
    'huit': 8, 'neuf': 9, 'dix': 10,
    'uno': 1, 'una': 1, 'due': 2, 'tre': 3, 'quattro': 4, 'cinque': 5, 'sette': 7,
    'otto': 8, 'nove': 9, 'dieci': 10,
    'один': 1, 'одна': 1, 'одного': 1, 'два': 2, 'две': 2, 'три': 3, 'четыре': 4,
    'пять': 5, 'шесть': 6, 'семь': 7, 'восемь': 8, 'девять': 9, 'десять': 10,
    'двух': 2, 'трёх': 3, 'трех': 3, 'четырёх': 4, 'четырех': 4, 'пяти': 5, 'шести': 6,
    'семи': 7, 'восьми': 8, 'девяти': 9, 'десяти': 10,
}

NUM = (r'(?:(?<!\d)\d{1,2}(?!\d)|(?<!\w)(?:' + '|'.join(sorted(NUM_WORDS, key=len, reverse=True))
       + r')(?!\w))')
# A child word stands alone, or follows an Arabic proclitic glued to it (و and, ب with,
# ل for, ف so; وال/بال/لل end in ل): "وطفل عنده 7". Measured 23 Dec: without the
# proclitics 40 Arabic party turns lost their child.
CHILD = (r'(?:(?<![^\W\d_])|(?<=[وبلف]))(?:welad|awlad|atfal|children|child|kids|kid|أطفال|اطفال|ولاد|أولاد|طفل|اولاد'
         r'|kindern|kinder|enfants|enfant|bambini|bambino|bimbi|bimbo'
         r'|ребёнок|ребёнка|ребенок|ребенка|детей|дети)(?:ي|نا|هم|ة)?(?!\w)')
ADULT = (r'(?<!\w)(?:adults|adult|people|persons|person|pax|بالغين|كبار|أفراد|افراد|اشخاص|أشخاص|نفر'
         r'|erwachsene|erwachsenen|erwachsener|adultes|adulte|adulti|adulto'
         r'|взрослых|взрослые|взрослый|взрослого)(?!\w)')

MONTHS = {
    'january': 1, 'february': 2, 'march': 3, 'april': 4, 'may': 5, 'june': 6, 'july': 7,
    'august': 8, 'september': 9, 'october': 10, 'november': 11, 'december': 12,
    'يناير': 1, 'فبراير': 2, 'مارس': 3, 'أبريل': 4, 'ابريل': 4, 'مايو': 5, 'يونيو': 6,
    'يوليو': 7, 'أغسطس': 8, 'اغسطس': 8, 'سبتمبر': 9, 'أكتوبر': 10, 'اكتوبر': 10,
    'نوفمبر': 11, 'ديسمبر': 12,
}


def norm(text):
    return (text or '').translate(AR_DIGITS).lower()


def number(tok):
    tok = (tok or '').strip().lower()
    if tok.isdigit():
        return int(tok)
    return NUM_WORDS.get(tok)


# A list of ages after the child word: "8 and 10", "4, 5", "8,10", "8 و 10".
AGE_SEP = re.compile(r'\s*(?:,|/|&|\+|and|und|et|y|e|w|و|и)\s*')
NOT_AGE = re.compile(r'\s*(?:adults?|people|persons?|pax|بالغين|كبار|أفراد|افراد|اشخاص|أشخاص|نفر'
                     r'|erwachsene\w*|adultes?|adulti|взросл\w*)')


def age_chain(seg):
    """Read a run of ages from the start of seg: '8 and 10' is two children, not one.

    Measured 24 Dec: "2 adults with children aged 8 and 10" priced one child (2050 for a
    cruise that is 2730), because the list was only read when a count came before it.
    Stops at the first number that cannot be an age and at an adults word, so
    "children aged 8 and 10 for 2 adults" reads two ages and not three.
    """
    out = []
    while True:
        m = re.match(r'\s*(\d{1,2})(?!\d)', seg)
        if not m:
            return out
        age = int(m.group(1))
        if age > 17 or NOT_AGE.match(seg[m.end():]):
            return out
        out.append(age)
        sep = AGE_SEP.match(seg[m.end():])
        if not sep:
            return out
        seg = seg[m.end() + sep.end():]


# A client who changes their mind mid-conversation says so: "we said 3 adults, but actually
# make it 2". Measured 23 Dec: the resolver read the first count and priced 3.
CHANGE = re.compile(r'(actually|make it|change it|rather|instead|on second thought'
                    r'|خلاص|خليها|خليهم|بدل|plut[oô]t|plutot|invece|eigentlich|stattdessen'
                    r'|вообще|лучше|на самом деле)', re.I)


def parse_party(message):
    """Return (adults, children_ages, notes)."""
    return _parse_party(message)[:3]


def _parse_party(message):
    """Return (adults, children_ages, notes, ages_uncertain).

    ages_uncertain is True when an age range reaching 12 is the only word on the ages,
    so no total can be stated until each child's age is known.

    Two rules that a wrong invoice taught us:
    - a stated total party size with a stated number of children inside it means the
      adults are the remainder ("17 people, five of them children" is 12 and 5);
    - an age range with a count means that many children in that range, never one
      child per year ("five children between 2 and 14" is five children).
    """
    t = norm(message)
    notes = []
    total = None
    adults = None
    ages = []
    uncertain = False

    # a total party size: "we are 17 people", "17 of us", "17 pax"
    m = re.search(r'(?:we are |there are |we\'re |احنا )(' + NUM + r')(?=\s*(?:,|of|people|persons?|pax|أفراد|افراد|اشخاص|أشخاص|نفر|$))', t)
    if m and number(m.group(1)) is not None:
        total = number(m.group(1))
    if total is None:
        m = re.search(r'(' + NUM + r')\s*(?:of us|people|persons?|pax|أفراد|افراد|اشخاص|أشخاص|نفر)', t)
        if m and number(m.group(1)) is not None:
            total = number(m.group(1))

    # explicit adults: "2 adults"
    m = re.search(r'(' + NUM + r')\s*(?:adults?|بالغين|كبار)', t)
    if m and number(m.group(1)) is not None:
        adults = number(m.group(1))
    # a change of mind: the last count the client gave is the one they mean
    if CHANGE.search(t):
        found = re.findall(r'(' + NUM + r')\s*(?:adults?|بالغين|كبار|adultes?|adulti'
                           r'|erwachsene\w*|взросл\w*)', t)
        nums = [number(x) for x in found if number(x) is not None]
        # "make it 4" with no noun, and the Arabic dual that names two people without a number
        m2 = re.search(r'(?:make it|change it to|خليها|خليهم|بدل)\s*(' + NUM + r')', t)
        if m2 and number(m2.group(1)) is not None:
            nums.append(number(m2.group(1)))
        if re.search(r'(شخصين|فردين|two of us|both of us)', t):
            nums.append(2)
        if nums and len(nums) > 1:
            adults = nums[-1]
            notes.append('the client changed the party, so the last count wins')

    # children with a count and an age range: "five of the children are between 2 and 14"
    m = re.search(r'(' + NUM + r')\s+(?:of\s+(?:the\s+)?|of\s+them\s+|including\s+)?' + CHILD
                  + r'\s+(?:are|is)?\s*(?:between|من|بين)\s*(\d{1,2})\s*(?:and|to|و|ل)\s*(\d{1,2})', t)
    range_end = None
    if m:
        n, lo, hi = number(m.group(1)), int(m.group(2)), int(m.group(3))
        ages = [None] * n
        range_n = n
        range_end = m.end()
        range_notes = [f'{n} children, ages given as a range {lo}-{hi}']
        if hi >= 12:
            uncertain = True
            range_notes.append(f'{n} children aged {lo}-{hi}; the range reaches 12, so ask for each '
                               f"child's age before stating a total")
        notes += range_notes

    # children with ages listed: "2 welad 3andohom 5 w 10 sanawat". The whole thread is
    # parsed as one text, so a complete list given after a range replaces the range.
    if not ages or range_end is not None:
        m = re.compile(r'(' + NUM + r')\s*' + CHILD + r'[^.]{0,25}?(?:3andohom|andohom|aged|عندهم|عمرهم)\s*(.+)'
                       ).search(t, range_end or 0)
        if m and range_end is not None:
            n = number(m.group(1))
            found = [int(x) for x in re.findall(r'\d{1,2}', m.group(2)) if int(x) <= 90]
            # only a list for as many children as the range counted replaces it (or a change of mind)
            if n and len(found) >= n and (n == range_n or CHANGE.search(t)):
                ages = found[:n]
                notes = [x for x in notes if x not in range_notes]
                uncertain = False
        elif m:
            n = number(m.group(1))
            found = [int(x) for x in re.findall(r'\d{1,2}', m.group(2)) if int(x) <= 90]
            if found:
                ages = (found[:n] + [None] * (n - len(found))) if n else found
                if n and len(found) < n:
                    notes.append(f'{n} children named, {len(found)} ages given')
            elif n:
                ages = [None] * n

    # "a child aged 10", "children aged 8 and 10", "kids aged 8, 10 and 12"
    if not ages or all(a is None for a in ages):
        for m in re.finditer(r'(?:a |an |one |my |واحد )?' + CHILD
                             + r'[^.]{0,15}?(?:aged|is|عمره|عندو|عنده|عندها|عمرها)'
                             + r'(?=\s*[\(\[]?\s*\d)', t):
            found = age_chain(t[m.end():])
            if found:
                ages.extend(found)
                break

    # the same list in the other languages: "enfants de 8 et 10 ans", "Kindern im Alter
    # von 8 und 10", "اطفال عندهم 8 و 10 سنين"
    if not ages or all(a is None for a in ages):
        m = re.search(CHILD + r'[^.]{0,30}?(?:im\s+alter\s+von|alter\s+von|возрасте'
                      r'|de|des|di|von|عندهم|عمرهم|أعمارهم|اعمارهم|بأعمار|باعمار)\s*', t)
        if m:
            found = age_chain(t[m.end():])
            if found:
                ages = found

    # "2 kids (8 and 10)", "children 8 and 10": ages right after the child word
    if not ages or all(a is None for a in ages):
        m = re.search(r'(?:(' + NUM + r')\s*)?' + CHILD + r'\s*[\(\[]?\s*', t)
        if m:
            found = age_chain(t[m.end():])
            if found:
                n = number(m.group(1)) if m.group(1) else None
                ages = (found[:n] + [None] * max(0, n - len(found))) if n else found

    # children with a count only: "five children", "2 kids"
    if not ages:
        m = re.search(r'(' + NUM + r')\s*(?:of\s+(?:the\s+)?|of\s+them\s+|including\s+)?' + CHILD, t)
        if m and number(m.group(1)) is not None:
            ages = [None] * number(m.group(1))

    # German "ein Kind", "zwei Kind": the singular is a child, unlike English "kind"
    if not ages:
        m = re.search(r'(?<!\w)(ein|eine|einem|einen|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn)'
                      r'\s+kind(?:es)?(?!\w)', t)
        if m and number(m.group(1)) is not None:
            ages = [None] * number(m.group(1))

    if re.search(r'(no children|no kids|بدون أطفال|مفيش أطفال|mafeesh atfal'
                 r'|keine kinder|ohne kinder|pas d.enfants|aucun enfant|sans enfant'
                 r'|nessun bambino|senza bambini|без детей|нет детей)', t):
        ages = []
        notes.append('no children')

    # "we are four not two": the corrected number wins
    mc = re.search(r'(' + NUM + r')\s*(?:not|مش|لا)\s*(' + NUM + r')', t)
    if mc and number(mc.group(1)) and adults is None and total is None:
        adults = number(mc.group(1))
        notes.append('corrected headcount wins')

    # Arabic dual
    if adults is None and total is None and re.search(r'(فردين|شخصين|اتنين افراد|two of us|both of us)', t):
        adults = 2
        notes.append('dual form read as two')

    adults, ages = party_other_languages(t, adults, ages)

    # a total party size that includes the children: the adults are the remainder
    if total is not None:
        if ages:
            adults = max(0, total - len(ages))
            notes.append(f'{total} people in total, {len(ages)} of them children, so {adults} adults')
        elif adults is None:
            adults = total

    if re.search(r'(me,\s*my wife|my wife and i|انا ومراتي)', t) and re.search(r'(son|daughter|ابني|ابنتي|بنتي)', t):
        adults, ages = 2, [None]
        notes.append('couple plus one child')

    return adults, ages, notes, uncertain



# ---------------------------------------------------------------- other languages
# Measured 22 Dec: the party phrases of the four other supported languages were not read
# at all, so "3 adultes et un enfant de 7 ans" priced three adults and "3 Erwachsene und
# ein 7-jähriges Kind" priced nothing. These patterns only ever fill a slot the earlier
# rules left empty, so a phrase the parser already read keeps the value it had.
ADULT_W = r'(?:erwachsene[nmrs]?|adultes?|adulti?|adulto|взросл\w+)'
# "kind of 3 hour tour" is English, not a child of 3; German "Kind von 7" still reads
CHILD_W = (r'(?:(?<![^\W\d_])|(?<=[وبلف]))(?:children|child|kids|kid|kinder(?:n)?|kind(?:es)?(?!\s+of\b)|enfants?'
           r'|bambin[oi]|bimbi?|ребён\w+|ребен\w+|дет(?:ей|и|ям))(?:ي|نا|هم|ة)?(?!\w)')
AGE_UNIT = (r'(?:jährig\w*|jahre?n?|ans?|anni|anno|лет|года|год|years?[- ]old|year[- ]old)'
            r'(?![a-zà-ÿа-я])')


WE_ARE = {'вдвоём': 2, 'вдвоем': 2, 'втроём': 3, 'втроем': 3, 'вчетвером': 4,
          'впятером': 5, 'вшестером': 6}


def party_other_languages(t, adults, ages):
    """Adults and a child's age in French, German, Italian and Russian."""
    if adults is None:
        # "veniamo in tre", "siamo in quattro": the party stated as how many of us
        m = re.search(r'(?:siamo|veniamo)\s+(?:in\s+)?(' + NUM + r')\b', t)
        if m and number(m.group(1)):
            adults = number(m.group(1))
    collective = None
    if adults is None:
        for w, v in WE_ARE.items():
            if w in t:
                adults = v
                collective = v
                break
    if adults is None:
        m = re.search(r'(?<![\w])(' + NUM + r')\s*' + ADULT_W, t)
        if m and number(m.group(1)) is not None:
            adults = number(m.group(1))
    if not ages or (len(ages) == 1 and ages[0] is None):
        # the age comes before the child: "7-jähriges Kind", "7-year-old child"
        m = re.search(r'(' + NUM + r')\s*[- ]?\s*(?:jährig\w*|years?[- ]old|year[- ]old)(?![a-z])', t)
        if m and number(m.group(1)) is not None:
            ages = [number(m.group(1))]
        else:
            m = re.search(r'(' + NUM + r')\s*[- ]?\s*' + AGE_UNIT + r'\s*(?:alt\w+\s*)?' + CHILD_W, t)
            if m and number(m.group(1)) is not None:
                ages = [number(m.group(1))]
            else:
                # the child comes before the age: "un enfant de 7 ans", "ребёнка 7 лет"
                m = re.search(CHILD_W + r'[^.]{0,25}?(' + NUM + r')\s*' + AGE_UNIT, t)
                if m and number(m.group(1)) is not None:
                    ages = [number(m.group(1))]
                else:
                    # "a child of 7", "ребёнок семи лет": the age with no unit after it
                    m = re.search(CHILD_W + r'\s*(?:of|de|von|di|с|about)?\s*(' + NUM + r')\b', t)
                    if m and number(m.group(1)) is not None:
                        ages = [number(m.group(1))]
    if collective is not None and ages and re.search(r'(?<!\w)с\s+' + CHILD_W, t):
        # Russian collective numerals count the whole group: "едем втроём с ребёнком семи лет"
        # is three people travelling, the child among them, not three adults plus a child.
        # Measured 27 Dec: read as 3 adults and 1 child it quoted 2025 EGP for a party the
        # client described as two adults and a child, which is 1475 EGP.
        adults = max(0, collective - len(ages))
    return adults, ages


def parse_dates(message):
    t = norm(message)
    months = '|'.join(sorted(MONTHS, key=len, reverse=True))
    out = {}
    m = re.search(r'(\d{1,2})\s*(?:to|until|-|–|ل|الى|إلى)\s*(\d{1,2})\s*(' + months + r')', t)
    if m:
        out = {'start_day': int(m.group(1)), 'end_day': int(m.group(2)), 'month': MONTHS[m.group(3)]}
    else:
        m = re.search(r'(\d{1,2})\s*(' + months + r')', t)
        if m:
            out = {'start_day': int(m.group(1)), 'end_day': int(m.group(1)), 'month': MONTHS[m.group(2)]}
    return out


def resolve(message, cat=None, items=None, lang='en'):
    """Everything the model should not have to work out for itself."""
    adults, ages, notes, uncertain = _parse_party(message)
    count = len(ages)
    for note in notes:
        m = re.match(r'(\d+) children', note)
        if m:
            count = int(m.group(1))
    out = {'adults': adults, 'children': ages, 'children_count': count,
           'dates': parse_dates(message), 'notes': notes}
    out['ages_uncertain'] = uncertain
    if cat is not None and items and not out['ages_uncertain']:
        out['quote'] = cat.quote(items, adults or 0, ages or [], lang)
    return out


def block(resolved, lang='en'):
    """The RESOLVED SLOTS text handed to the model beside FACTS."""
    lines = ["RESOLVED SLOTS (computed by code from the client's messages; use these, do not recompute)"]
    if resolved.get('adults') is not None:
        lines.append(f"- adults: {resolved['adults']}")
    if resolved.get('children'):
        ages = [a for a in resolved['children'] if a is not None]
        shown = f"{min(ages)}-{max(ages)}" if len(ages) > 3 else str(ages)
        lines.append(f"- children: {resolved.get('children_count') or len(resolved['children'])}" + (f", ages {shown}" if ages else ', ages not given'))
    elif resolved.get('children') == []:
        lines.append('- children: none')
    if resolved.get('dates'):
        d = resolved['dates']
        if d.get('start_day') == d.get('end_day'):
            lines.append(f"- date: day {d['start_day']}, month {d['month']}")
        else:
            lines.append(f"- dates: day {d['start_day']} to {d['end_day']}, month {d['month']}")
    q = resolved.get('quote')
    if q and q['lines']:
        for line in q['lines']:
            lines.append(f"- line: {line['id']} {line['unit']} x {line['adults']} adults"
                         + (f" + {line['child_units']:g} child units" if line['child_units'] else '')
                         + f" = {line['amount']} EGP")
        lines.append(f"- subtotal: {q['subtotal']} EGP")
        lines.append(f"- service fee: {q['fee']} EGP")
        lines.append(f"- TOTAL: {q['total']} EGP  <-- the only total you may state")
    if resolved.get('notes'):
        lines.append('- notes: ' + '; '.join(resolved['notes']))
    return '\n'.join(lines)
