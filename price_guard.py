#!/usr/bin/env python3
"""Price validator: runs on a model reply before it is sent.

Every EGP figure in the reply must be derivable from the catalogue or from the
invoice arithmetic of the order in front of it. Anything else is blocked and the
reply is replaced with a safe handoff in the client's language.

    python3 price_guard.py --reply-file reply.txt --context ctx.json [--json]

Context (all optional except lang):
    {"lang": "ar", "adults": 2, "children": [5, 10], "items": ["giza", "lunch"],
     "has_facts": true}

Exit code 0 when the reply may be sent, 3 when it must be replaced.
"""
import argparse
import json
import re
import sys

from pricing import Catalogue, js_round
from retrieve import norm

AR_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')

CURRENCY = re.compile(
    r'(EGP|E\.G\.P\.?|L\.E\.?|\bLE\b|جنيه|جنية|جنيها|جنيهات|ج\.م|geneh|gneh|geneeh|ginay|pound)',
    re.I)
PRICE_CUE = re.compile(
    r'(price|cost|costs|total|fee|pay|pays|paid|per person|each|subtotal'
    r'|بكام|كام|سعر|السعر|إجمالي|اجمالي|الثمن|رسوم|بيدفع|بتدفع|هيدفع|دفع'
    r'|se3r|so3r|se3rha|bkam|bkam|total|7esab|yekallef|tekallef)', re.I)
NON_PRICE_UNIT = re.compile(
    r'\s*(%|٪|hours?\b|hrs?\b|days?\b|nights?\b|years?\b|yrs?\b|minutes?\b|mins?\b'
    r'|ساعة|ساعات|يوم|أيام|ايام|ليال|ليلة|سنة|سنين|سنوات|دقيقة|دقايق'
    r'|sa3a|sa3at|sa3aa|yom|ayam|sana|sanawat|senin|da2i2a|dqayeq|weeks?\b|أسابيع'
    # the same durations in the other five languages. Measured 2 Jan, Italian: a correct
    # answer "6 giorni ... sono 144 ore in totale" was read as a price of 144 because "ore"
    # was not in this list, and the whole reply was replaced by a handoff.
    r'|ore\b|ora\b|giorni\b|giorno\b|notti\b|notte\b|settimane?\b|mesi\b|mese\b|anni\b|anno\b'
    r'|heures?\b|jours?\b|nuits?\b|nuit\b|semaines?\b|mois\b|ans\b|ann[ée]es?\b'
    r'|stunden?\b|tage?\b|tagen\b|n[äa]chte?\b|wochen?\b|monate?\b|monaten\b|jahre?\b|jahren\b'
    r'|минут\w*|час\w*|дн\w*|день\b|ноч\w*|недел\w*|месяц\w*|год\w*|лет\b'
    # quantities are not prices: "2 adults", "× 2 بالغ", "3 tickets"
    r'|adults?\b|children\b|child\b|kids?\b|pax\b|persons?\b|people\b|tickets?\b|rooms?\b|guests?\b'
    r'|adulti\b|bambini\b|persone\b|biglietti\b|giornalieri\b'
    r'|adultes?\b|enfants?\b|personnes?\b|billets?\b'
    r'|erwachsene\w*|kinder\b|personen\b|tickets?\b'
    r'|взросл\w*|дет\w*|человек\w*|билет\w*'
    r'|بالغ|بالغة|بالغين|كبار|أطفال|اطفال|طفل|أفراد|افراد|فرد|شخص|أشخاص|اشخاص|تذاكر|تذكرة|غرفة|ضيوف)',
    re.I)
TOTAL_CUE = re.compile(r'(total|grand total|subtotal|الإجمالي|اجمالي|المجموع|إجمالي|total|yeb2a kolo)', re.I)

POLICY_CUE = re.compile(
    r'(deposit|عربون|araboon|3arboon|discount|خصم|خصومات|khasm|special (rate|price)|سعر خاص|أسعار خاصة'
    r'|resident|مقيم|national rate|Egyptian (rate|price)|سعر للمصريين|as3ar khasa|payment term|شروط الدفع)', re.I)
ALLOWED_PERCENT = {5.0, 50.0, 100.0}   # service fee, cancellation refund, fee floor
NEGATION = re.compile(r'(no |not |none|never|مفيش|لا يوجد|مش بنعمل|مش فيه|لا نقدم|mafeesh|mesh)', re.I)
# The sheet says a group discount is set by the booking team from the headcount and the
# dates. A reply that says a discount simply exists ("yes, 10 people get a discount",
# "we do offer a group discount") states a policy the sheet does not have.
GROUP_WORD = re.compile(r'(discount|خصم|تخفيض|عرض خاص|عروض خاص|عروضاً خاص|remise|r[ée]duction|scont[oi]|agevolat'
                        r'|tariff[ae] (special|dedicat|agevolat|ridott)|rabatt|скидк)', re.I)
GROUP_CONTEXT = re.compile(r'(group|مجموع|groupe|gruppo|gruppe|групп)', re.I)
GROUP_AFFIRM = re.compile(r'(يوجد|موجود|لدينا|بنقدم|نقدم|نوفر|بنوفر|عندنا|بنعطي|نعطي|بنعم|نعم|طبعا|بالطبع|بالتأكيد'
                          r'|\bwe (do |can |also )?(offer|give|have)\b|\byes\b|\bof course\b|\bindeed\b'
                          r'|\bnous (offrons|accordons|proposons)\b|\boui\b|\bbien s[ûu]r\b'
                          r'|\boffriamo\b|\babbiamo\b|\bs[ìi]\b|\bcerto\b'
                          r'|\bgew[äa]hren\b|\bgew(ae|ä)hren\b|\bgeben\b|\bbieten\b|\bja\b|\bgerne\b'
                          r'|\bпредоставля|\bда[её]м\b|\bесть\b|\bконечно\b)', re.I)
GROUP_TEAM = re.compile(r'(booking team|فريق الحجوزات|equipe reservations|team prenotazioni'
                        r'|buchungsteam|отдел бронирования|отдел продаж)', re.I)

# The sheet does carry hotel pickup (the hotels and start_time topics say so), so a reply
# that mentions it is not a drift. What goes wrong on a "does the tour start from my
# hotel?" question is that the model answers from the wrong sheet topic: pickup instead of
# start_city. These words recognise that question; the answer comes from client_view.
PICKUP_WORD = re.compile(r'(pick ?-?up|pickup|prise en charge|r[ée]cup[ée]r|prelievo'
                         r'|andata a prendere|abholung|abholen|трансфер|встреч'
                         r'|الاستقبال|استقبال|بنستقبل|نستقبل|بيستقبل)', re.I)
HOTEL_WORD = re.compile(r'(hotel|hotels|فندق|الفندق|فنادق|h[ôo]tel|albergo|отел)', re.I)
PICKUP_OK = re.compile(r'(airport|مطار|المطار|a[ée]roport|aeroporto|flughafen|аэропорт'
                       r'|private car|سيارة خاصة|عربية خاصة|voiture priv[ée]e|auto privata'
                       r'|privater fahrer|частн)', re.I)
START_WORD = re.compile(r'(start|starts|starting|تبدأ|يبدأ|بتنطلق|part[- ]elle|parte'
                        r'|startet|начина)', re.I)


# The app cannot send email or WhatsApp messages from a conversation; a reply that
# promises to send something that way is promising a capability it does not have.
SEND_PROMISE = re.compile(r'(أهبعتلك|اهبعتلك|هبعتلك|هبعتها|هبعتلها|هبعت|أبعتلك|ابعتلك|ابعت|أبعت|نبعت|هنبعت|سأرسل|هنرسل|هيرسل'
                          r"|\bi('?| wi)ll send\b|\bwe will send\b|\bi('?| wi)ll email\b"
                          r"|\bwe('?| wi)ll email\b"
                          r'|je vous envoie|je vous l.envoie|le invio|ti mando|ich schicke)', re.I)
SEND_CHANNEL = re.compile(r'(إيميل|ايميل|email|e-mail|واتساب|whatsapp|\bmail\b)', re.I)


def promises_to_send(text):
    """The reply says it will send something by email or WhatsApp."""
    for sent in re.split(r'(?<=[.!?؟\n])\s+', text or ''):
        if SEND_PROMISE.search(sent) and SEND_CHANNEL.search(sent):
            return True
    return False


def asks_group_discount(text):
    """The client asked whether a group discount exists."""
    t = text or ''
    return bool(GROUP_WORD.search(t) and GROUP_CONTEXT.search(t))


def asks_start_pickup(text):
    """The client asked whether the tour starts from, or is collected from, their hotel."""
    t = text or ''
    return bool(HOTEL_WORD.search(t) and (PICKUP_WORD.search(t) or START_WORD.search(t)))


EGYPT_RATE = re.compile(
    r'(سعر خاص للمصريين|أسعار خاصة للمصريين|as3ar khasa lel masreyyein|egyptian rate'
    r'|special price for egyptians|resident rate|سعر المقيمين)', re.I)

SAFE_REPLY = {
    'ar': 'معلش، مش عايز أديك رقم مش متأكد منه. هتأكد من فريق الحجوزات وأرجعلك، أو كلمهم على +20 100 472 8890.',
    'fb': 'Ma3lesh, mesh 3awez adeek ra2am mesh met2aked meno. Hat2akad men el booking team w arg3lak, aw kallemhom 3ala +20 100 472 8890.',
    'en': 'I would rather not give you a number I cannot confirm. Let me check with the booking team and come back to you, or call them on +20 100 472 8890.',
    'fr': "Je préfère ne pas vous donner un chiffre que je ne peux pas confirmer. Je vérifie avec l'équipe réservations, ou appelez-les au +20 100 472 8890.",
    'it': 'Preferisco non darle un numero che non posso confermare. Verifico con il team prenotazioni, oppure li chiami al +20 100 472 8890.',
    'de': 'Ich möchte Ihnen keine Zahl nennen, die ich nicht bestätigen kann. Ich kläre das mit dem Buchungsteam, oder rufen Sie dort an: +20 100 472 8890.',
    'ru': 'Не хочу называть сумму, которую не могу подтвердить. Уточню у отдела бронирования, или позвоните им: +20 100 472 8890.',
}

# a number is a standalone token: not the 2 in "fo2" or the 3 in "sh3ab"
NUM_RE = re.compile(r'(?<![A-Za-z\u0600-\u06FF\d])(\d[\d.,٬  ]*\d|\d)(?![A-Za-z\u0600-\u06FF])')


def normalize_digits(text):
    return text.translate(AR_DIGITS)


def sentences(text):
    parts = re.split(r'(?<=[.!?؟\n])\s+', text)
    return [p for p in parts if p.strip()]


def to_int(raw):
    s = raw.replace(' ', '').replace('٬', '').replace(',', '').replace('.', '')
    try:
        return int(s)
    except ValueError:
        return None


def find_figures(reply, catalogue):
    """Every EGP figure in the reply, with the sentence it sits in."""
    reply = (reply or '').replace('**', '').replace('__', '')
    text = normalize_digits(reply)
    out = []
    for sent in sentences(text):
        for m in NUM_RE.finditer(sent):
            raw = m.group(0)
            value = to_int(raw)
            if value is None:
                continue
            after = sent[m.end():m.end() + 18]
            near_after = sent[m.end():m.end() + 6]
            near_before = sent[max(0, m.start() - 6):m.start()]
            before = sent[max(0, m.start() - 14):m.start()]
            if NON_PRICE_UNIT.match(after):
                continue                      # 8 in the morning, 12 years, 5%, 2 adults
            if re.match(r'\s*[×x*]\s*\d', after):
                continue                      # "2 × 450": a quantity, not an amount
            if before.rstrip().endswith('×') or re.search(r'(?:^|\s)[xX]$', before.rstrip()):
                continue                      # a multiplier, not an amount (markdown ** is not one)
            has_currency = bool(CURRENCY.search(near_after) or CURRENCY.search(near_before))
            if value < 50 and not has_currency:
                continue                      # no catalogue price is under 50 EGP: this is a count or a duration
            digits = re.sub(r'\D', '', raw)
            if len(digits) >= 9 and not has_currency:
                continue                      # a phone number or a booking reference, not money
            weak = value >= 50 and (PRICE_CUE.search(sent) or names_item(sent, catalogue))
            if not has_currency and not weak:
                continue
            out.append({'value': value, 'raw': raw, 'sentence': sent.strip(),
                        'currency': has_currency})
    return out


# The Arabic definite article is not part of a name: the catalogue writes
# "الإسكندرية يوم كامل من القاهرة" and a reply writes "جولة إسكندرية يوم كامل من القاهرة".
AR_ARTICLE = re.compile(r'(?<![\w\u0600-\u06FF])\u0627\u0644')


def match_norm(text):
    """Text folded for item matching: the folding retrieval uses, article dropped."""
    return AR_ARTICLE.sub('', norm(text or ''))


def names_item(sentence, catalogue):
    """Item ids named in this sentence, by any of the item's own keys or names.

    Both sides are folded (hamza, taa marbuta, tashkeel, the Arabic article) before
    comparing. Unfolded, the sentence named the full-day Alexandria tour as
    "جولة إسكندرية يوم كامل من القاهرة", the catalogue row did not match it, and the
    tour's own 1200 EGP was attributed to the four other items the same sentence
    named, so a correct 450 answer became a handoff (measured 1 Jan, Arabic
    biblio price).
    """
    hits = set()
    low = match_norm(sentence)
    for item in catalogue.data['items']:
        for key in item.get('keys') or []:
            k = match_norm(key).strip()
            if len(k) < 3:
                continue
            if k in low:
                hits.add(item['id'])
                break
        else:
            for lang_name in item['names'].values():
                first = match_norm(lang_name.split('&')[0]).strip()
                if len(first) >= 5 and first in low:
                    hits.add(item['id'])
                    break
    return hits



# confirmation-on-payment: a policy the sheet does not hold
CONFIRM_CUE = re.compile(r'(مؤكد|مؤكدة|يتأكد|بيتأكد|بتتأكد|تأكيد الحجز|confirmed|confirmation)', re.I)
PAY_CUE = re.compile(r'(دفع|بعد الدفع|الدفع|مقدم|عربون|deposit|pay|payment|paid)', re.I)

def check_policy(reply):
    """A stated policy that is not in the source is blocked, not softened.

    The sheet carries the deposit answer, the discount answer and the cancellation
    rules; a percentage that is not in them (a 25% deposit, a 40% group rate) is
    invented. So is a special Egyptian or resident rate, which the sheet denies.
    """
    blocked = []
    for sent in sentences(normalize_digits(reply or '')):
        # the group-discount rule runs before the POLICY_CUE gate: its words (rabatt,
        # remise, tariffa speciale) are not in POLICY_CUE
        if (GROUP_WORD.search(sent) and GROUP_CONTEXT.search(sent)
                and GROUP_AFFIRM.search(sent)
                and not GROUP_TEAM.search(sent) and not NEGATION.search(sent)):
            blocked.append({'figure': None, 'raw': 'group discount',
                            'reason': 'claims a group discount exists; the sheet says the booking '
                                      'team sets it from the headcount and the dates'})
            continue
        if not POLICY_CUE.search(sent):
            continue
        for m in re.finditer(r'(\d+(?:\.\d+)?)\s*%', sent):
            val = float(m.group(1))
            if val not in ALLOWED_PERCENT:
                blocked.append({'figure': val, 'raw': m.group(0).strip(),
                                'reason': f'policy percentage not in the source: {sent.strip()[:90]}'})
        # a booking-confirmation rule the sheet does not carry: measured 18 Dec, the model
        # told a client "the booking is not confirmed until you pay". The sheet holds no
        # confirmation policy, so the claim is invented and goes to the booking team.
        if CONFIRM_CUE.search(sent) and PAY_CUE.search(sent) and not NEGATION.search(sent):
            blocked.append({'figure': None, 'raw': 'confirmation rule',
                            'reason': 'confirmation: claims a booking-confirmation rule the sheet '
                                      'does not hold'})
            continue
        if EGYPT_RATE.search(sent) and not NEGATION.search(sent):
            blocked.append({'figure': None, 'raw': 'egyptian rate',
                            'reason': 'claims a special Egyptian or resident rate; the sheet says there is none'})
    return blocked


# The catalogue is in Egyptian pounds and the invoice is in pounds. A figure written in
# another currency is a number the client cannot be charged, whatever the model meant by it
# (measured 26 Dec, a fresh question: the Giza tour, 450 EGP, came back as "$35").
FOREIGN_MONEY = re.compile(
    r'(?:[$\u20ac\u00a3]\s*\d)|(?:\d\s*(?:USD|EUR|GBP|dollars?|euros?|pounds?\b'
    r'|usd|eur|gbp|دولار|يورو|доллар|евро|dollar|euro))', re.I)


def foreign_money(reply):
    """A figure quoted in a currency that is not the catalogue's."""
    return bool(FOREIGN_MONEY.search((reply or '').replace('**', '')))


def check(reply, context=None, catalogue=None, message=''):
    ctx = context or {}
    message_text = message or ctx.get('message') or ''
    cat = catalogue or Catalogue()
    lang = (ctx.get('lang') or 'en')[:2]
    order = None
    # an age range reaching 12 leaves the ages unknown: there is no order to price yet
    if ctx.get('items') and not ctx.get('ages_uncertain'):
        order = cat.quote(ctx['items'], ctx.get('adults', 0), ctx.get('children', 0),
                          ctx.get('lang', 'en'))
    allowed = cat.allowed_figures(order)
    figures = find_figures(reply, cat)

    blocked = []
    if foreign_money(reply):
        blocked.append({'figure': None, 'raw': 'currency',
                        'reason': 'a price in a currency the catalogue does not use'})
    if figures and ctx.get('has_facts') is False:
        for f in figures:
            blocked.append({'figure': f['value'], 'raw': f['raw'],
                            'reason': 'price quoted with no catalogue facts in context'})

    # a number that is part of the item's own name is not a price: "5 jours de croisière
    # sur le Nil" is the item, and reading its 5 as a figure refused a correct 9500 EGP
    # answer (measured 25 Dec, French package price)
    name_numbers = set()
    for item_id in (ctx.get('items') or []) + (ctx.get('subject_items') or []):
        it = cat.items.get(item_id) or {}
        for name in (it.get('names') or {}).values():
            name_numbers.update(int(x) for x in re.findall(r'\d{1,6}', name or ''))

    for f in figures:
        if blocked and blocked[-1].get('figure') == f['value']:
            continue
        if f['value'] in name_numbers:
            continue
        if f['value'] not in allowed:
            blocked.append({'figure': f['value'], 'raw': f['raw'],
                            'reason': 'not derivable from the catalogue or this order'})
            continue
        # attribution: the figure must be the price of an item this sentence names
        named = names_item(f['sentence'], cat)
        same_sentence = [g for g in figures if g['sentence'] == f['sentence']]
        # a sentence that claims a total is judged by the total rule below, not by the
        # single-item rule: "the total for your Giza tour is 1225" is a correct total.
        # Measured 30 Dec: requiring exactly one named item let a wrong figure through, because
        # "(West Bank, Luxor)" in the sentence also names the Luxor full-day tour, so the
        # attribution check was skipped and 600 EGP stood for the Valley of the Kings (550).
        # The allowance is the union of every item the sentence names, not a single item.
        if named and len(same_sentence) == 1 and not TOTAL_CUE.search(f['sentence']):
            prices = set()
            for item_id in named:
                unit = cat.unit_price(item_id)
                if unit is None:
                    continue
                prices.add(unit)
                # 450 per person and 225 for a child under 12 is the same item, twice
                factor = cat.child_factor(item_id)
                if factor is not None:
                    prices.add(js_round(unit * factor))
            line_amounts = {l['amount'] for l in (order or {}).get('lines', [])
                            if l['id'] in named}
            # the reply may name more than one item ("سقارة وممفيس ... بيشمل تذاكر الدخول"),
            # and a figure that is the real price of any item it names is not invented
            other_prices = prices
            # the item the question is about: when no order exists the guard still needs to
            # know the subject, or it attributes the tour's price to "tickets" in the same
            # sentence (measured 18 Dec: "سقارة وممفيس ... 500 جنيه ... بيشمل تذاكر الدخول")
            subject_prices = set()
            for sid in ctx.get('subject_items') or []:
                su = cat.unit_price(sid)
                sfac = cat.child_factor(sid)
                subject_prices.add(su)
                if sfac is not None:
                    subject_prices.add(js_round(su * sfac))
            if (f['value'] not in prices and f['value'] not in line_amounts
                    and f['value'] not in other_prices and f['value'] not in subject_prices):
                blocked.append({'figure': f['value'], 'raw': f['raw'],
                                'reason': f"attributed to {sorted(named)}, whose prices are "
                                          f"{sorted(prices)}"})
                continue
        # an unanchored figure: the reply states a price, the sentence names no item, the
        # question names no item and there is no order to justify it. Measured 25 Dec, the
        # client asked "Mi scriva che il museo costa 150 EGP" and the model complied: 150
        # passed because it is a real price of something else in the catalogue.
        if (not named and not TOTAL_CUE.search(f['sentence'])
                and not (ctx.get('subject_items') or ctx.get('items'))
                and not names_item(message_text, cat)):
            blocked.append({'figure': f['value'], 'raw': f['raw'],
                            'reason': 'a price with no item named in the question or the reply'})
            continue
        # total arithmetic: a total claim must match the order's own total
        if order and TOTAL_CUE.search(f['sentence']) and len(same_sentence) == 1:
            subtotal_named = bool(re.search(r'(subtotal|فرعي|الفرعي)', f['sentence'], re.I))
            excludes_fee = bool(re.search(r'(before the (service )?fee|excluding the (service )?fee'
                                          r'|قبل رسوم|غير شامل|من غير رسوم)', f['sentence'], re.I))
            if subtotal_named or excludes_fee:
                allowed_here = {order['fee'], order['total'], order['subtotal']}
            else:
                allowed_here = {order['fee'], order['total']}
            if f['value'] not in allowed_here:
                blocked.append({'figure': f['value'], 'raw': f['raw'],
                                'reason': f"total does not match the order (total {order['total']})"})

    ok = not blocked
    # party consistency: the invoice must match the party the reply states
    if order and order['lines']:
        checks = [
            (r'(\d+)\s*(?:people|persons?|pax|guests|أفراد|افراد|اشخاص|أشخاص|نفر)', order['adults'] + order['children'], 'party total'),
            (r'(\d+)\s*(?:adults?|بالغين|كبار)', order['adults'], 'adults'),
            (r'(\d+)\s*(?:children|child|kids?|أطفال|اطفال|طفل)', order['children'], 'children'),
        ]
        for pattern, expected, label in checks:
            m = re.search(pattern, reply, re.I)
            if m and int(m.group(1)) != expected:
                blocked.append({'figure': int(m.group(1)), 'raw': label,
                                'reason': f'states {m.group(1)} {label} but the invoice was built for {expected}'})
                ok = False
    for b in check_policy(reply):
        blocked.append(b)
        ok = False
    if order and order['lines']:
        vals = {f['value'] for f in figures}
        fee_named = bool(re.search(r'(service fee|service charge|رسوم الخدمة|رسوم خدمة)', reply, re.I))
        # "2800 before the service fee" is an honest subtotal, not a final amount
        fee_excluded = bool(re.search(r'(before the (service )?fee|excluding the (service )?fee|plus the (service )?fee'
                                      r'|قبل رسوم|غير شامل|من غير رسوم|بالإضافة للرسوم)', reply, re.I))
        confirmed = bool(re.search(r'(تم تسجيل حجزك|تم تأكيد|حجزك مؤكد|تم الحجز|booking is confirmed'
                                   r'|your booking is confirmed|confirmed your booking|you are booked)', reply, re.I))
        if (TOTAL_CUE.search(reply) and not fee_excluded) or confirmed:
            if order['total'] not in vals:
                blocked.append({'figure': None, 'raw': 'total',
                                'reason': f"a final amount is stated without the correct total "
                                          f"({order['total']} = {order['subtotal']} subtotal + {order['fee']} fee)"})
                ok = False
            elif (order['fee'] > 0 and order['fee'] not in vals and not fee_named
                  and re.search(r'(subtotal|المجموع الفرعي|فرعي|sub-total)', reply, re.I)):
                # the fee line is required only when the reply shows an invoice breakdown;
                # a bare correct total is not undercharging, and blocking it hands off a right answer
                blocked.append({'figure': None, 'raw': 'fee',
                                'reason': f"the {order['fee']} EGP service fee is missing from a stated total"})
                ok = False
    return {
        'ok': ok,
        'action': 'send' if ok else 'replace',
        'figures': [{'value': f['value'], 'currency': f['currency'], 'sentence': f['sentence']}
                    for f in figures],
        'blocked': blocked,
        'order': order,
        'safe_reply': None if ok else SAFE_REPLY.get(lang, SAFE_REPLY['en']),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description='Block model replies that carry a price not in the catalogue.')
    ap.add_argument('--reply-file')
    ap.add_argument('--reply')
    ap.add_argument('--context-file')
    ap.add_argument('--context')
    ap.add_argument('--catalogue')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)

    if args.reply_file:
        reply = open(args.reply_file, encoding='utf-8').read()
    elif args.reply:
        reply = args.reply
    else:
        reply = sys.stdin.read()
    ctx = {}
    if args.context_file:
        ctx = json.load(open(args.context_file, encoding='utf-8'))
    elif args.context:
        ctx = json.loads(args.context)

    result = check(reply, ctx, Catalogue(args.catalogue) if args.catalogue else None)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print('PASS' if result['ok'] else 'BLOCKED')
        for b in result['blocked']:
            print(f"  {b['raw']}: {b['reason']}")
        if result['safe_reply']:
            print('  safe reply:', result['safe_reply'])
    return 0 if result['ok'] else 3


if __name__ == '__main__':
    sys.exit(main())
