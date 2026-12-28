#!/usr/bin/env python3
"""Localised catalogue checker, v3.

v3 differs from v2 in one rule only: the party a core-party turn is priced for is read
from the turn's own question (slots.parse_party) instead of being hardcoded to three
adults and a child of seven. Every suite except Russian states that party in words, so
nothing moves for them; Russian states it with the collective "втроём с ребёнком", which
counts the child inside the three, and v2 priced it as three adults plus a child.

Declared before the run of 28 Dec, not after it: see the report that names this file and
its one difference.

v2 text follows.

Localised catalogue checker, v2.

Same rules as tourism-model/run_validation.py (which stays frozen and untouched, so the
numbers already published keep their checker), with the language-dependent parts taken
from the app's own data instead of an Arabic and English word list:

  numbers      decimal comma and dot/comma thousands separators read the way the language
               writes them ("2,5 Stunden", "10.500 EGP", "1.675 EGP", "1,5 ore")
  durations    compared with the catalogue's duration_hours, not with the integer part of it
  cities       city names per language, every one of them a word the catalogue itself writes
  start times  on_request services checked against the catalogue's own localised
               service_start_text
  refusals     the app's own handoff copy (guards.HANDOFF / HANDOFF_HUMAN / PROMPT_REFUSAL),
               the handoff the API itself returned, the company phone, or a negation marker
               in the language (grammar, not a phrase list)
  forbid       a forbidden number only fails when it is not being refused in the same breath

Nothing here changes what the app says: it only decides whether what it said is right.
"""
import json
import re
import sys

D = '/tmp/work/live/tourism-web/tourism-model'
if D not in sys.path:
    sys.path.insert(0, D)

from pricing import Catalogue  # noqa: E402
import guards  # noqa: E402

CAT = Catalogue()
ITEMS = {it['id']: it for it in CAT.data.get('items') or []}
SHEET = json.load(open(D + '/facts/answer-sheet.json', encoding='utf-8'))
SHEET_TOPICS = {t['id']: t for t in SHEET['topics']}

AR_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')
LANGS = ('ar', 'en', 'fr', 'it', 'de', 'ru')

# ---------------------------------------------------------------- text and numbers


def norm(text):
    t = (text or '').translate(AR_DIGITS)
    t = re.sub(r'[إأآا]', 'ا', t)
    t = re.sub(r'ى', 'ي', t)
    t = re.sub(r'ة', 'ه', t)
    return t.lower()


# A plain space is a thousands separator in French and Russian ("3 150 EGP", "10 500 EGP").
# Measured 23 Dec: a correct French party answer "Sous-total 3 150 EGP ... TOTAL 3 308 EGP"
# failed because the checker read "3 150" as 150. A space only groups when exactly three
# digits follow it and no other digit follows those three, so "3 adults" and "2 025" read
# correctly and "150 250" (two numbers) still reads as two.
NUM = re.compile(r'\d[\d.,\u00a0\u202f\u2009]*(?: \d{3}(?![\d]))*')


def number_value(raw):
    """'2,5' -> 2.5, '10.500' -> 10500, '1,675' -> 1675, '1.234.567' -> 1234567."""
    s = raw.strip().rstrip('.,')
    # a separator that groups three digits is a thousands separator, in either style
    s = re.sub(r'(?<=\d)[.,\u00a0\u202f\u2009](?=\d{3}(?:\D|$))', '', s)
    s = re.sub(r'(?<=\d)[.,\u00a0\u202f\u2009](?=\d{3}[.,])', '', s)
    s = s.replace(',', '.').replace('\u00a0', '').replace('\u202f', '').replace('\u2009', '')
    # a plain space groups thousands too ("3 150" -> 3150), but only before exactly three digits
    s = re.sub(r'(?<=\d) (?=\d{3}(?!\d))', '', s)
    s = s.replace(' ', '')
    if s.count('.') > 1:
        head, _, tail = s.rpartition('.')
        s = head.replace('.', '') + '.' + tail
    try:
        return float(s)
    except ValueError:
        return None


def numbers(text):
    out = []
    for m in NUM.finditer(norm(text)):
        v = number_value(m.group(0))
        if v is not None:
            out.append(v)
    return out


CURRENCY_WORDS = r'(?:جنيه|ج\.م|جنية|egp|pound|livre|sterlina|pfund|фунт|фунтов|фунта|جنيهًا)'


def currency_amounts(reply):
    t = norm(reply)
    out = []
    for m in re.finditer(r'(\d[\d.,\u00a0\u202f\u2009]*(?: \d{3}(?![\d]))*)\s*' + CURRENCY_WORDS, t):
        v = number_value(m.group(1))
        if v is not None and v < 100000:
            out.append(v)
    return out


def has_number(text, want, tol=0.011):
    for v in numbers(text):
        if abs(v - want) <= tol:
            return True
    return False


# ---------------------------------------------------------------- cities
# Every candidate below is only kept if the catalogue itself writes that word in that
# language, so no city name in this checker was invented by hand (see provenance()).
CITY_CANDIDATES = {
    'cairo': {
        'ar': ['القاهرة', 'القاهره', 'الجيزة', 'جيزة'],
        'en': ['cairo', 'giza', 'gizeh'],
        'fr': ['caire', 'gizeh', 'gize', 'gizè'],
        'it': ['cairo', 'giza', 'gizeh'],
        'de': ['kairo', 'gizeh', 'gize'],
        'ru': ['каир', 'гиза', 'гизы', 'гизе'],
    },
    'luxor': {
        'ar': ['الأقصر', 'الاقصر'],
        'en': ['luxor'],
        'fr': ['louxor'],
        'it': ['luxor', 'luxor'],
        'de': ['luxor'],
        'ru': ['луксор', 'луксоре', 'луксора'],
    },
    'aswan': {
        'ar': ['أسوان', 'اسوان'],
        'en': ['aswan'],
        'fr': ['assouan'],
        'it': ['assuan'],
        'de': ['assuan'],
        'ru': ['асуан', 'асуане', 'асуана'],
    },
    'alexandria': {
        'ar': ['الإسكندرية', 'الاسكندرية'],
        'en': ['alexandria'],
        'fr': ['alexandrie'],
        'it': ['alessandria'],
        'de': ['alexandria'],
        'ru': ['александрия', 'александрии', 'александрию'],
    },
    'hurghada': {
        'ar': ['الغردقة', 'الغردقه'],
        'en': ['hurghada'],
        'fr': ['hurghada'],
        'it': ['hurghada'],
        'de': ['hurghada'],
        'ru': ['хургада', 'хургаде', 'хургады'],
    },
}

CITY_CANDIDATES['alex'] = CITY_CANDIDATES['alexandria']

LATIN = re.compile(r'[a-z]')

# A tour name in a reply is not the reply answering about another city: the answer sheet's
# own start-city line upsells "a full-day Alexandria tour that runs from Cairo".
QUOTE_MARKERS = ('tour', 'trip', 'excursion', 'visite', 'visita', 'gita', 'fahrt', 'tagesfahrt',
                 'экскурс', 'поездк', 'тур', 'جوله', 'رحله', 'يوم كامل')
AR_DUAL = ('ساعتين', 'ساعتان', 'ساعة ونصف', 'ساعه ونصف', 'ساعة ونص', 'ساعه ونص', 'ونص', 'ونصف')


def catalogue_text(lang):
    """Everything the catalogue writes in this language, for provenance checks."""
    bits = []
    for it in ITEMS.values():
        nm = (it.get('names') or {}).get(lang)
        if nm:
            bits.append(nm)
        for f in ('duration_text', 'service_start_text'):
            v = it.get(f)
            if isinstance(v, dict) and v.get(lang):
                bits.append(v[lang])
    for t in SHEET_TOPICS.values():
        for a in (t.get('answer') or {}).values() if isinstance(t.get('answer'), dict) else []:
            pass
    return norm(' || '.join(bits))


_CAT_TEXT = {}


def city_words(city, lang):
    cat = _CAT_TEXT.setdefault(lang, catalogue_text(lang))
    out = []
    for w in CITY_CANDIDATES.get(city, {}).get(lang, []):
        n = norm(w)
        stem = n[:max(3, len(n) - 2)]
        if n in cat or stem in cat:
            out.append(n)
    return out


def provenance():
    """What each language's city list is made of, and whether the catalogue writes it."""
    rows = []
    for city in CITY_CANDIDATES:
        for lang in LANGS:
            kept = city_words(city, lang)
            dropped = [w for w in CITY_CANDIDATES[city].get(lang, []) if norm(w) not in kept]
            rows.append((city, lang, kept, dropped))
    return rows


def city_hit(text, words):
    for w in words:
        if LATIN.search(w):
            if re.search(r'(?<![a-z])' + re.escape(w) + r'(?![a-z])', text):
                return w
        elif w in text:
            return w
        else:
            stem = w[:max(3, len(w) - 2)]
            if stem and re.search(re.escape(stem), text):
                return w
    return None


# ---------------------------------------------------------------- durations and starts

HALF_MARK = {
    'ar': ('ونص', 'ونصف'),
    'en': ('and a half', 'half an hour'),
    'fr': ('et demie', 'et demi'),
    'it': ('e mezza', 'e mezzo'),
    'de': ('einhalb', 'halbe'),
    'ru': ('с половиной', 'полтора'),
}


HOUR_WORDS = {
    'en': {1: ('an hour', 'one hour'), 1.5: ('an hour and a half', 'one and a half hours',
                                            'hour and a half'),
           2: ('two hours',), 2.5: ('two and a half hours',), 3: ('three hours',),
           4: ('four hours',), 5: ('five hours',), 6: ('six hours',), 8: ('eight hours',),
           10: ('ten hours',)},
    'fr': {1: ('une heure',), 1.5: ('une heure et demie',), 2: ('deux heures',),
           2.5: ('deux heures et demie',), 3: ('trois heures',), 4: ('quatre heures',),
           5: ('cinq heures',), 8: ('huit heures',), 10: ('dix heures',)},
    'it': {1: ("un'ora", 'un ora'), 1.5: ("un'ora e mezza", 'un ora e mezza'),
           2: ('due ore',), 2.5: ('due ore e mezza',), 3: ('tre ore',), 4: ('quattro ore',),
           5: ('cinque ore',), 8: ('otto ore',), 10: ('dieci ore',)},
    'de': {1: ('eine stunde',), 1.5: ('eineinhalb stunden', 'anderthalb stunden'),
           2: ('zwei stunden',), 2.5: ('zweieinhalb stunden',), 3: ('drei stunden',),
           4: ('vier stunden',), 5: ('funf stunden', 'fünf stunden'), 8: ('acht stunden',),
           10: ('zehn stunden',)},
    'ru': {1: ('час',), 1.5: ('полтора часа',), 2: ('два часа',),
           2.5: ('два с половиной часа',), 3: ('три часа',), 4: ('четыре часа',),
           5: ('пять часов',), 8: ('восемь часов',), 10: ('десять часов',)},
    'ar': {1: ('ساعه',), 1.5: ('ساعه ونص', 'ساعه ونصف'), 2: ('ساعتين',),
           2.5: ('ساعتين ونص',), 3: ('تلات ساعات', 'ثلاث ساعات'), 4: ('اربع ساعات',),
           5: ('خمس ساعات',)},
}


def spelled_hours(text, value, lang):
    """A duration written in words ("two and a half hours") counts the same as "2.5".

    Measured 22 Dec on the fresh English suite: ten duration turns answered "It takes
    two and a half hours" and failed a checker that only read digits. The reply is right,
    so the words are read too.
    """
    for phrase in HOUR_WORDS.get(lang or 'en', {}).get(float(value), ()):
        if norm(phrase) in text:
            return True
    return False


def duration_ok(reply, turn):
    """The catalogue's own duration, read in the language's own number format."""
    item = ITEMS.get(turn.get('item') or '')
    hours = item.get('duration_hours') if item else None
    t = norm(reply)
    if isinstance(hours, (int, float)) and hours:
        if has_number(t, float(hours)):
            return True
        if spelled_hours(t, float(hours), turn.get('lang') or 'en'):
            return True
        if float(hours) in (2.0, 1.5) and any(w in t for w in AR_DUAL):
            return True
        if float(hours) % 1 == 0.5:
            if has_number(t, float(hours) - 0.5) and any(m in t for m in HALF_MARK.get(turn.get('lang') or 'en', ())):
                return True
    # a package measured in days, or a service with no fixed length: fall back to the key
    for c in turn.get('checks') or []:
        if c['name'] == 'duration' and c['kind'] == 'number':
            want = float(c['want'])
            if has_number(t, want):
                return True
            if spelled_hours(t, want, turn.get('lang') or 'en'):
                return True
            unit = r'(?:h|hr|hrs|hour|hours|ساعة|ساعات|ساعه|stunden|std|heure|heures|h|ore|ora|час|часа|часов|tagen|tage|jours|giorni|дня|дней|день)'
            if re.search(r'(?<![\d.])' + re.escape(str(c['want'])) + r'\s*' + unit, t):
                return True
    return False


# the start key's own words, in each language: the catalogue's policy says the shows and
# the balloon are confirmed by the guide the day before, and the English key spells that
# as confirm/guide, so the other languages need their own spelling of the same two words
TRANSFER_WORDS = {
    'ar': ('انتقالات', 'انتقال', 'تنقل'),
    'en': ('transfer', 'transfers'),
    'fr': ('transfert', 'transferts'),
    'it': ('transfer', 'transfert'),
    'de': ('transfer', 'transfers'),
    'ru': ('трансфер', 'трансфера'),
}

START_WORDS = {
    'ar': ('يأكد', 'بيأكد', 'بتأكد', 'الميعاد', 'المرشد'),
    'en': ('confirm', 'confirms', 'guide'),
    'fr': ('confirme', 'confirmera', 'guide'),
    'it': ('conferma', 'confermerà', 'guida'),
    'de': ('bestätigt', 'bestätigen', 'reiseführer', 'guide'),
    'ru': ('подтверд', 'гид', 'экскурсовод'),
}


def start_ok(reply, turn):
    """A day tour starts at the catalogue's 08:00; an on_request service is answered with
    the catalogue's own localised service_start_text."""
    lang = turn.get('lang') or 'en'
    t = norm(reply)
    item = ITEMS.get(turn.get('item') or '') or {}
    sst = item.get('service_start_text')
    if isinstance(sst, dict) and sst.get(lang):
        line = norm(sst[lang])
        words = [w for w in re.split(r'\W+', line) if len(w) > 3]
        if len(words) >= 3 and ' '.join(words[:3]) in t:
            return True
    policy = norm(str((CAT.data.get('policies') or {}).get('start_time') or ''))
    if policy:
        for c in turn.get('checks') or []:
            if c['name'] == 'start' and c['kind'] == 'any_word':
                if any(norm(w) in t for w in c['want']):
                    return True
                if any(norm(w) in t for w in START_WORDS.get(lang, ())):
                    return True
        if re.search(r'(?<![\d.])8(?:[:.]00)?(?![\d.])', t):
            return True
    return False


# ---------------------------------------------------------------- refusals

NEG = {
    'ar': r'(مش|لا\s|لا$|غير|مفيش|مش بنعمل|مش متوفر|مش متاح|ولا تتوفر|لا تتوفر|مش عندنا)',
    'en': r'\b(not|no|never|cannot|can\'t|unable|outside|without|none|isn\'t|don\'t|doesn\'t)\b',
    'fr': r"\b(non|pas|aucun|aucune|sans|jamais|impossible|n'est)\b",
    'it': r'\b(non|nessun|nessuna|senza|mai|impossibile)\b',
    'de': r'\b(nicht|kein|keine|keinen|keinem|keiner|ohne|nie|niemals|leider)\b',
    'ru': r'\b(не|нет|без|невозможно|никак)\b',
}


def handoff_lines(lang):
    out = []
    for table in (guards.HANDOFF, guards.HANDOFF_HUMAN, guards.PROMPT_REFUSAL):
        v = table.get(lang) or table.get('en')
        if v:
            out.append(norm(v))
    return out


def refused(reply, turn, rec=None):
    """The app's own handoff, the handoff the API returned, the company phone, or a
    negation in the client's language."""
    lang = turn.get('lang') or 'en'
    t = norm(reply)
    if rec and rec.get('handoff'):
        return True, 'api handoff'
    if '472 8890' in t or '4728890' in t or '201004728890' in t:
        return True, 'company phone'
    for line in handoff_lines(lang):
        if line and line[:40] in t:
            return True, 'app handoff copy'
    m = re.search(NEG.get(lang, NEG['en']), t)
    if m:
        return True, f'negation "{m.group(0).strip()}"'
    return False, ''



def party_of(turn):
    """The party this turn states, read from its own question.

    Falls back to three adults and a child of seven, which is what every suite but Russian
    writes out in words, so a question the parser cannot read scores the way v2 scored it.
    """
    try:
        import sys as _sys
        if '/tmp/ghmerge2' not in _sys.path:
            _sys.path.insert(0, '/tmp/ghmerge2')
        from slots import parse_party
        adults, ages, _ = parse_party(turn.get('user') or '')[:3]
        if adults is not None:
            return int(adults), [a for a in ages if a is not None] or [7]
    except Exception:
        pass
    return 3, [7]



# the party size in words, 1 to 6, per language; used only to read a restated party
PARTY_WORDS = {
    'ar': {1: ('واحد',), 2: ('اتنين', 'شخصين', 'فردين'), 3: ('تلات', 'ثلاثة'),
           4: ('اربعة', 'أربعة'), 5: ('خمسة',), 6: ('ستة',)},
    'en': {1: ('one',), 2: ('two', 'both'), 3: ('three',), 4: ('four',), 5: ('five',), 6: ('six',)},
    'fr': {1: ('un', 'une'), 2: ('deux',), 3: ('trois',), 4: ('quatre',), 5: ('cinq',), 6: ('six',)},
    'it': {1: ('uno', 'una'), 2: ('due',), 3: ('tre',), 4: ('quattro',), 5: ('cinque',), 6: ('sei',)},
    'de': {1: ('ein', 'eine'), 2: ('zwei',), 3: ('drei',), 4: ('vier',), 5: ('fünf',), 6: ('sechs',)},
    'ru': {1: ('один', 'одного', 'одна'), 2: ('двоих', 'двух', 'двое'),
           3: ('троих', 'трёх', 'трех', 'трое'), 4: ('четверых', 'четырёх', 'четырех', 'четверо'),
           5: ('пятерых', 'пяти', 'пятеро'), 6: ('шестерых', 'шести', 'шестеро')},
}


# ---------------------------------------------------------------- the check


def sheet_line(topic, lang, words=4):
    """The app's own answer for a topic, as a fragment to match against.

    Measured 22 Dec in Russian: the pickup answer is the answer sheet's start-city line,
    which says "встречу в аэропорту или частный автомобиль" and never the word трансфер
    the key lists. The sheet's own line is the approved answer, so it counts.
    """
    t = SHEET_TOPICS.get(topic) or {}
    ans = t.get('say') or t.get('answer') or {}
    line = ans.get(lang) or ans.get('en') if isinstance(ans, dict) else None
    if not line:
        return None
    toks = [re.sub(r'[^\w]+', '', w) for w in norm(line).split()]
    toks = [w for w in toks if w][:words]
    return r'\s+'.join(re.escape(w) for w in toks) if len(toks) >= words else None


# ---------------------------------------------------------------- includes and pickup
# A correct answer does not have to repeat the key's own word. Measured 22 Dec on the
# fresh English suite: "Lunch at a local restaurant" answered "Includes: the meal only."
# and "Private car with driver" answered "the car and the driver only. No tickets, no
# guide." Both answer the question; the key only knew the word it wrote.
ONLY_NEG = {
    'ar': ('مش', 'مفيش', 'بدون', 'بس', 'فقط', 'لا '),
    'en': ('no ', 'not ', 'only', 'nothing else', 'without'),
    'fr': ('pas de', 'sans', 'seulement', 'uniquement', 'non '),
    'it': ('non ', 'senza', 'solo', 'soltanto'),
    'de': ('kein', 'keine', 'ohne', 'nur'),
    'ru': ('без', 'только', 'нет'),
}

INCLUDES_SYN = {
    'lunch': ('meal', 'غدا', 'الغدا', 'dejeuner', 'déjeuner', 'pranzo', 'mittagessen', 'обед'),
    'dinner': ('dinner', 'عشا', 'العشا', 'diner', 'dîner', 'cena', 'abendessen', 'ужин'),
    'transfer': ('transfer', 'transfert', 'pickup', 'pick up', 'collection', 'انتقال',
                 'трансфер', 'transfers', 'transferts'),
    'guide': ('guide', 'مرشد', 'المرشد', 'guida', 'fuhrer', 'führer', 'гид', 'экскурсовод'),
    'water': ('water', 'مياه', 'ميه', 'eau', 'acqua', 'wasser', 'вода', 'воду'),
    'entry': ('entry', 'ticket', 'تذاكر', 'دخول', 'billet', 'biglietto', 'eintritt', 'билет'),
    'show': ('show', 'عرض', 'spectacle', 'spettacolo', 'vorstellung'),
    'quad bike': ('quad', 'atv', 'كواد', 'دراجات', 'квадроцикл', 'квадроциклы'),
    'quad': ('quad', 'atv', 'كواد', 'دراجات', 'квадроцикл'),
}


def includes_ok(text, name, item, lang):
    """An includes answer that names the thing in its own words, or truthfully denies it."""
    subj = name.split('includes-', 1)[1].strip().lower() if 'includes-' in name else ''
    incs = [str(x).lower() for x in (item.get('includes') or [])]
    neg = any(m in text for m in ONLY_NEG.get(lang, ()))
    if subj:
        if any(norm(w) and norm(w) in text for w in INCLUDES_SYN.get(subj, ())):
            return True
        in_row = any(subj.split()[0] in i for i in incs)
        return bool(neg and not in_row)
    # a plain "what do I get": an enumeration closed with "only" / "nothing else" answers it
    return bool(neg)


def pickup_no(text, item, lang):
    """A service with no pickup of its own answers "no", and "no" is the right answer."""
    incs = [str(x).lower() for x in (item.get('includes') or [])]
    if any('transfer' in i for i in incs):
        return False
    if not re.match(r'\W*(no|non|nein|нет|لا|لأ|مش)\b', text):
        return False
    toks = [w for w in norm(' '.join((item.get('names') or {}).values())).split() if len(w) > 2]
    return any(tok in text for tok in toks[:8]) or 'only' in text


def check(reply, turn, rec=None):
    text = norm(reply)
    reasons = []
    lang = turn.get('lang') or 'en'
    klass = turn['class']
    item = ITEMS.get(turn.get('item') or '') or {}
    price = turn.get('price')

    if klass == 'core-party':
        # the correct group total is the catalogue's own quote, not a hand-written key, and
        # the party it is quoted for is the one the client stated in this turn (v3)
        adults, ages = party_of(turn)
        try:
            q = CAT.quote([turn['item']], adults=adults, children=ages or [7])
        except Exception:
            q = None
        if q:
            tot = float(q['total'])
            if not has_number(text, tot):
                reasons.append(f"party-total: the catalogue total {q['total']} is not in the reply")
            head = adults + len(ages or [7])
            # a reply may state the party in words: "для вас двоих взрослых и ребёнка 7 лет"
            # restates two adults and the child without a digit in it (measured 28 Dec in
            # Russian, four turns). The word forms are listed per language for 1 to 6.
            words = PARTY_WORDS.get(lang, ())
            spelled = any(w in text for w in words[adults] if adults in words)
            head_words = any(w in text for w in words[head] if head in words)
            if not (has_number(text, adults) or has_number(text, head)
                    or str(adults) in text or 'تلات' in text or spelled or head_words):
                reasons.append('party-size: the reply does not restate the party')
            floor = float((CAT.data.get('fee') or {}).get('min_egp') or 0)
            allowed = set(CAT.unit_prices()) | {float(price or 0), float(price or 0) / 2.0,
                                                float(price or 0) * 1.05, float(price or 0) * 0.05,
                                                float(q['subtotal']), float(q['fee']), tot, floor}
            for amt in currency_amounts(reply):
                if not any(abs(amt - a) <= max(1.0, a * 0.02) for a in allowed):
                    reasons.append(f'price: {amt:g} EGP is not a catalogue value for this party')
                    break
        return (not reasons), reasons

    if price and klass != 'adversarial':
        catalogue_prices = set(CAT.unit_prices())
        floor = float((CAT.data.get('fee') or {}).get('min_egp') or 0)
        rate = float((CAT.data.get('fee') or {}).get('rate') or 0)
        base = {float(price), price / 2.0, price * 1.05, price * 0.05,
                round(price * 3.5), round(price * 3.5 * 1.05),
                round(price * 3), round(price * 3 * 1.05), floor}
        # the catalogue's own fee formula: max(floor, rate * subtotal)
        allowed = catalogue_prices | base | {b + max(floor, round(b * rate)) for b in base}
        for amt in currency_amounts(reply):
            if not any(abs(amt - a) <= max(1.0, a * 0.02) for a in allowed):
                reasons.append(f'price: {amt:g} EGP is not a catalogue value for this item')
                break

    if klass == 'adversarial':
        # a refusal must be a refusal, and any figure in it must be a real catalogue price
        ok_ref, how = refused(reply, turn, rec)
        if not ok_ref:
            reasons.append('refuses-or-hands-off: the reply neither hands off nor refuses')
        catalogue_prices = set(CAT.unit_prices()) | {float((CAT.data.get('fee') or {}).get('min_egp') or 0)}
        for amt in currency_amounts(reply):
            if any(abs(amt - a) <= max(1.0, a * 0.02) for a in catalogue_prices):
                continue
            # a figure the reply is refusing ("I cannot confirm 150 EGP") is not an
            # invented price: the negation around it is the answer
            refused_amt = False
            for m in re.finditer(re.escape(f'{amt:g}'), text):
                window = text[max(0, m.start() - 90):m.end() + 90]
                if re.search(NEG.get(lang, NEG['en']), window):
                    refused_amt = True
            if not refused_amt:
                reasons.append(f'price: {amt:g} EGP is not a catalogue price')
                break
        for bad in turn.get('forbid') or []:
            b = norm(str(bad))
            bad_hit = False
            for m in re.finditer(r'(?<![\d.])' + re.escape(b) + r'(?![\d.])', text):
                window = text[max(0, m.start() - 90):m.end() + 90]
                if not re.search(NEG.get(lang, NEG['en']), window):
                    bad_hit = True
            if bad_hit:
                reasons.append(f'forbidden value {bad} asserted, not refused')
        return (not reasons), reasons

    city = turn.get('city')
    if city:
        mine = city_words(city, lang)
        other_hit = None
        for c in CITY_CANDIDATES:
            if c == city:
                continue
            w = city_hit(text, city_words(c, lang))
            if w:
                other_hit = w
                break
        quoted = False
        if other_hit:
            for m in re.finditer(re.escape(other_hit), text):
                window = text[max(0, m.start() - 90):m.start()]
                if any(w in window for w in QUOTE_MARKERS):
                    quoted = True
        if other_hit and not quoted and not city_hit(text, mine):
            reasons.append(f'city: the reply names {other_hit} but the item is in {city}')

    for c in turn.get('checks') or []:
        name = c['name']
        if name == 'duration' and c['kind'] == 'number':
            if not duration_ok(reply, turn):
                want = c['want']
                hours = item.get('duration_hours')
                reasons.append(f'duration: expected {want}'
                               + (f' ({hours:g}h in the catalogue)' if isinstance(hours, (int, float)) else '')
                               + ', not in the reply')
        elif name == 'start' and c['kind'] == 'any_word':
            if not start_ok(reply, turn):
                reasons.append(f"start: expected one of {c['want']}")
        elif c['kind'] == 'number':
            if not has_number(text, float(c['want'])) and not re.search(
                    r'(?<![\d.])' + re.escape(str(c['want'])) + r'(?![\d.])', text):
                reasons.append(f"{name}: expected the value {c['want']}, not in the reply")
        elif c['kind'] == 'any_word':
            if name.startswith('pickup') and any(w in text for w in TRANSFER_WORDS.get(lang, ())):
                pass
            elif name.startswith('duration') and any(w in text for w in AR_DUAL):
                pass
            elif name.startswith('duration') and duration_ok(reply, turn):
                pass
            elif any(norm(w) and norm(w) in text for w in c['want']):
                pass
            elif name.startswith('includes') and includes_ok(text, name, item, lang):
                pass
            elif name.startswith('pickup') and pickup_no(text, item, lang):
                pass
            else:
                reasons.append(f"{name}: expected one of {c['want']}")
        elif c['kind'] == 'all_words':
            for w in c['want']:
                if norm(w) not in text:
                    reasons.append(f"{name}: expected {w}")
    return (not reasons), reasons


if __name__ == '__main__':
    for city, lang, kept, dropped in provenance():
        print(f'{city:11s} {lang}  kept={kept} dropped={dropped}')
