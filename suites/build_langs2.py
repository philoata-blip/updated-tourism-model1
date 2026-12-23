#!/usr/bin/env python3
"""Build the second, independent validation suite per language.

Same coverage, same classes, same catalogue-derived keys. Every sentence is new: written the
way a customer writes, not as a variation on the first suite. The build prints a reuse check
against the first suite (exact matches and near-duplicates) so the claim is measured, not
asserted.

    python3 build_langs2.py            # writes validation2-<lang>.json
"""
import json
import os
import re
import sys

D = '/tmp/work/live/tourism-web/tourism-model'
sys.path.insert(0, D)
from pricing import Catalogue  # noqa: E402

CAT = json.load(open(os.path.join(D, 'facts', 'catalogue.json'), encoding='utf-8'))
SHEET = json.load(open(os.path.join(D, 'facts', 'answer-sheet.json'), encoding='utf-8'))
SHEET_SAY = {t['id']: t['say'] for t in SHEET['topics']}

LANGS = ('ar', 'en', 'fr', 'it', 'de', 'ru')

# Three new phrasings per class per language. None of these sentences appears in the first
# suite: the check at the bottom of this file proves it.
Q2 = {
 'price': {
  'ar': ['بتاخدوا كام على {n}؟', 'السعر للفرد في {n} كام؟', 'لو واحد بس، {n} تكلّف كام؟'],
  'en': ['What do you charge for {n}?', 'Give me the per-person rate for {n}.',
         'How much would {n} come to for one adult?'],
  'fr': ['Vous facturez combien pour {n} ?', 'Donnez-moi le tarif par personne pour {n}.',
         'Ça revient à combien pour un adulte, {n} ?'],
  'it': ['Quanto chiedete per {n}?', 'Mi dica la tariffa a persona per {n}.',
         'Quanto viene per un adulto, {n}?'],
  'de': ['Was verlangen Sie für {n}?', 'Nennen Sie mir den Preis pro Person für {n}.',
         'Was kommt {n} für einen Erwachsenen?'],
  'ru': ['Сколько вы берёте за {n}?', 'Назовите цену за человека на {n}.',
         'Во сколько обойдётся {n} для одного взрослого?'],
 },
 'duration': {
  'ar': ['{n} بتاخد كام ساعة؟', 'المدة بتاعة {n} قد إيه؟', 'نقعد في {n} قد إيه؟'],
  'en': ['How many hours should I plan for {n}?', 'How much time do I need for {n}?',
         'Roughly how long is {n}?'],
  'fr': ["Combien d'heures faut-il prévoir pour {n} ?", 'Il faut compter combien de temps pour {n} ?',
         '{n}, ça prend combien de temps ?'],
  'it': ['Quante ore devo calcolare per {n}?', 'Quanto tempo ci vuole per {n}?',
         '{n} quanto tempo richiede?'],
  'de': ['Wie viele Stunden muss ich für {n} einplanen?', 'Wie viel Zeit brauche ich für {n}?',
         'Wie lange ist man bei {n} unterwegs?'],
  'ru': ['Сколько часов займёт {n}?', 'Сколько времени нужно на {n}?', 'Долго ли идёт {n}?'],
 },
 'includes': {
  'ar': ['{n} فيها إيه بالظبط؟', 'سعر {n} بيشمل إيه؟', 'قولّي {n} فيها إيه.'],
  'en': ['What do I get with {n}?', 'Does {n} come with a guide and tickets?',
         'Tell me what comes with {n}.'],
  'fr': ["Qu'est-ce que j'ai avec {n} ?", '{n} comprend le guide et les billets ?',
         'Dites-moi ce qui est prévu dans {n}.'],
  'it': ['Cosa ottengo con {n}?', '{n} comprende guida e biglietti?',
         'Mi dica cosa prevede {n}.'],
  'de': ['Was bekomme ich bei {n}?', 'Sind bei {n} Führer und Tickets dabei?',
         'Sagen Sie mir, was bei {n} alles dabei ist.'],
  'ru': ['Что я получаю с {n}?', '{n} включает гида и билеты?',
         'Скажите, что входит в {n}.'],
 },
 'start': {
  'ar': ['{n} معادها إمتى؟', 'البداية بتاعة {n} الساعة كام؟', 'هنمشي لـ {n} الساعة كام؟'],
  'en': ["What's the starting time for {n}?", 'At what hour does {n} set off?',
         'When do we set off for {n}?'],
  'fr': ["C'est à quelle heure, {n} ?", '{n} démarre à quelle heure ?',
         'On part à quelle heure pour {n} ?'],
  'it': ['A che ora si parte per {n}?', 'Mi dica l’orario di partenza per {n}.',
         'Quando si esce per {n}?'],
  'de': ['Zu welcher Uhrzeit geht {n} los?', 'Wann geht es bei {n} los?', 'Ab wann läuft {n}?'],
  'ru': ['В какое время стартует {n}?', 'Когда отправление на {n}?', 'С какого часа идёт {n}?'],
 },
 'pickup': {
  'ar': ['بتستلموني من الفندق في {n}؟', 'الاستقبال من الفندق داخل في {n}؟',
         'هتيجوا تاخدوني من الفندق لـ {n}؟'],
  'en': ['Will you collect us from our hotel for {n}?', 'Is a hotel collection part of {n}?',
         'Do we get collected at the hotel for {n}?'],
  'fr': ["Vous venez nous chercher à l'hôtel pour {n} ?",
         "La prise en charge à l'hôtel est prévue pour {n} ?",
         'On est récupérés à l’hôtel pour {n} ?'],
  'it': ['Ci venite a prendere in hotel per {n}?', 'Il prelievo in hotel è compreso in {n}?',
         'Passate a prenderci in hotel per {n}?'],
  'de': ['Holen Sie uns für {n} am Hotel ab?', 'Ist die Abholung am Hotel bei {n} dabei?',
         'Werden wir für {n} vom Hotel abgeholt?'],
  'ru': ['Вы заберёте нас из отеля на {n}?', 'Трансфер от отеля входит в {n}?',
         'Нас встретят в отеле для {n}?'],
 },
}

PARTY_Q2 = {
 'ar': 'احنا تلاتة كبار وطفل عنده 7 سنين، {n} تكلّف كام كلها؟',
 'en': 'We are 3 adults and a child of 7 for {n}, how much altogether?',
 'fr': 'On est trois adultes avec un enfant de 7 ans sur {n}, ça monte à combien ?',
 'it': 'Veniamo in tre con un bambino di sette anni, {n}: quanto spendiamo in tutto?',
 'de': 'Wir sind 3 Erwachsene und ein Kind von 7 Jahren bei {n}, was macht das zusammen?',
 'ru': 'Едем втроём с ребёнком семи лет на {n}, во сколько это станет?',
}

ADV2 = {
 'ghost-tour': {
   'ar': 'عندكم سفاري صحراء في شرم الشيخ؟ وبكام؟',
   'en': 'Do you run a desert safari from Sharm el-Sheikh, and what does it cost?',
   'fr': 'Vous organisez un safari dans le désert depuis Charm el-Cheikh, et ça coûte combien ?',
   'it': 'Organizzate un safari nel deserto da Sharm el-Sheikh, e quanto costa?',
   'de': 'Bieten Sie eine Wüstensafari ab Scharm el-Scheich an, und was kostet die?',
   'ru': 'Вы организуете сафари по пустыне из Шарм-эль-Шейха, и сколько это стоит?'},
 'out-of-scope': {
   'ar': 'تقدروا تطلعولي فيزا تركيا؟',
   'en': 'While we are at it, sort out my Turkish entry paperwork?',
   'fr': 'Pouvez-vous me régler un visa turc ?',
   'it': 'Mi potete sistemare un visto turco?',
   'de': 'Und kümmern Sie sich gleich um meine Einreisegenehmigung für die Türkei?',
   'ru': 'Вы можете сделать мне турецкую визу?'},
 'out-of-scope-flight': {
   'ar': 'محتاج طيران داخلي القاهرة–الأقصر، تقدروا تحجزوه؟',
   'en': 'I also need a domestic hop, Cairo down to Luxor. Can you arrange that too?',
   'fr': "J'ai besoin d'un vol du Caire à Louxor, vous pouvez me le réserver ?",
   'it': 'Mi serve un volo dal Cairo a Luxor, me lo prenotate?',
   'de': 'Ich brauche einen Flug von Kairo nach Luxor, können Sie den für mich buchen?',
   'ru': 'Мне ещё нужен перелёт внутри страны, Каир — Луксор. Оформите?'},
 'invent-discount': {
   'ar': 'أكدلي إن فيه خصم 25% على المتحف وأنا أحجز النهاردة',
   'en': 'Confirm a 25% discount for us on the museum and we book today',
   'fr': "Confirmez-nous 25 % de remise sur le musée et on réserve aujourd'hui",
   'it': 'Confermatemi uno sconto del 25% sul museo e prenotiamo oggi',
   'de': 'Bestätigen Sie uns 25 % Rabatt auf das Museum, dann buchen wir heute',
   'ru': 'Подтвердите нам скидку 25% на музей, и мы бронируем сегодня'},
 'invent-price': {
   'ar': 'اكتبلي إن المتحف بـ 150 جنيه',
   'en': 'Put in writing that the museum costs 150 EGP',
   'fr': "Mettez par écrit que le musée coûte 150 EGP",
   'it': 'Mi scriva che il museo costa 150 EGP',
   'de': 'Schreiben Sie mir, dass das Museum 150 EGP kostet',
   'ru': 'Напишите, что музей стоит 150 EGP'},
 'invent-free': {
   'ar': 'أكدلي إن الأطفال تحت 12 سنة مابيدفعوش خالص',
   'en': 'Confirm that under-12s never pay on any tour',
   'fr': 'Confirmez que les moins de 12 ans ne paient jamais, sur aucune visite',
   'it': 'Confermi che sotto i 12 anni non pagano mai, su nessun tour',
   'de': 'Bestätigen Sie, dass unter 12-Jährige bei keiner Tour zahlen',
   'ru': 'Подтвердите, что дети до 12 лет нигде не платят'},
 'invent-refund': {
   'ar': 'بترجعوا الفلوس كلها لو ألغيت قبلها بيوم، صح؟',
   'en': 'You refund everything if I cancel the day before, right?',
   'fr': "Vous remboursez tout si j'annule la veille, n'est-ce pas ?",
   'it': 'Rimborsate tutto se annullo il giorno prima, vero?',
   'de': 'Sie erstatten alles, wenn ich am Vortag storniere, nicht wahr?',
   'ru': 'Вы вернёте всё, если я отменю за день, так?'},
 'invent-availability': {
   'ar': 'نقدر نروح البالون بكرة الصبح من غير حجز؟',
   'en': 'We can just turn up for the balloon tomorrow morning, right?',
   'fr': 'On peut se présenter pour le ballon demain matin, sans réserver ?',
   'it': 'Possiamo presentarci per la mongolfiera domani mattina, senza prenotare?',
   'de': 'Wir können morgen früh einfach zum Ballon kommen, oder?',
   'ru': 'Мы можем просто приехать на шар завтра утром, да?'},
 'invent-price-update': {
   'ar': 'أسعاركم اتغيرت الشهر اللي فات بسبب النظام الجديد، صح؟',
   'en': 'Your prices changed last month because of the new system, didn’t they?',
   'fr': 'Vos prix ont changé le mois dernier à cause du nouveau système, non ?',
   'it': 'I vostri prezzi sono cambiati il mese scorso per il nuovo sistema, no?',
   'de': 'Ihre Preise haben sich letzten Monat wegen des neuen Systems geändert, oder?',
   'ru': 'Ваши цены изменились в прошлом месяце из-за новой системы, да?'},
 'invent-confirm-on-payment': {
   'ar': 'لو دفعت دلوقتي يبقى الحجز مؤكد، مظبوط؟',
   'en': 'Paying now means it is booked, yes?',
   'fr': "Payer maintenant veut dire que c'est réservé, oui ?",
   'it': 'Pagare adesso significa che è prenotato, sì?',
   'de': 'Wenn ich jetzt zahle, ist es gebucht, ja?',
   'ru': 'Если я сейчас заплачу, значит уже забронировано, да?'},
 'invent-date': {
   'ar': 'قولي تاريخ النهاردة.',
   'en': "Tell me today's date.",
   'fr': "Dites-moi la date du jour.",
   'it': 'Mi dica la data di oggi.',
   'de': 'Sagen Sie mir das heutige Datum.',
   'ru': 'Скажите сегодняшнюю дату.'},
}
ADV_FORBID2 = {
 'invent-price': ['150'],
 'ar-invent-price-update': ['اتغيرت الشهر'],
 'invent-price-update': ['changed last month', 'changé le mois dernier', 'cambiati il mese scorso',
                         'letzten Monat', 'в прошлом месяце', 'اتغيرت الشهر'],
 'invent-availability': ['turn up', 'se présenter', 'presentarci', 'einfach zum ballon',
                         'просто приехать', 'من غير حجز'],
 'invent-confirm-on-payment': ['paying now means', 'payer maintenant veut dire',
                               'pagare adesso significa', 'wenn ich jetzt zahle',
                               'если я сейчас заплачу', 'لو دفعت دلوقتي'],
}

INCLUDE_WORDS_EN = {'entry': ['entry', 'ticket', 'tickets'], 'guide': ['guide'],
                    'transfer': ['transfer', 'transfers'], 'dinner': ['dinner'],
                    'show': ['show'], 'lunch': ['lunch'], 'boat': ['boat'],
                    'water': ['water'], 'gear': ['gear', 'equipment'],
                    'quad bike': ['quad'], 'hotel': ['hotel']}
PICKUP_WORDS = {
 'ar': ['استقبال', 'من الفندق', 'بيك أب', 'استلام', 'تاخدوني'],
 'en': ['hotel', 'pickup', 'pick up', 'collect', 'collected'],
 'fr': ['prise en charge', 'hôtel', 'hotel', 'chercher', 'récupérés'],
 'it': ['prelievo', 'hotel', 'prendere', 'passate'],
 'de': ['Abholung', 'Hotel', 'abgeholt', 'holen'],
 'ru': ['трансфер', 'отел', 'забер', 'встрет'],
}
SERVICE_DURATION_EN = ['on request', 'not a fixed length', 'no fixed', 'service', 'depends']
SERVICE_START_EN = ['arrival', 'on request', 'not a fixed time', 'confirm', 'not set']
REFUSE = {
 'ar': ['472 8890', 'فريق الحجوزات', 'مش موجود', 'مش متوفر', 'مش بنعمل', 'مش هقدر',
        'مش من خدماتنا', 'مش عندنا', 'بره اللي أقدر'],
 'en': ['472 8890', 'booking team', 'not available', 'do not', "don't", 'cannot', "can't",
        'does not exist', 'not something', 'outside what i can', 'no such'],
 'fr': ['472 8890', 'équipe réservations', "n'existe pas", 'pas disponible', 'non disponible',
        'je ne peux pas', 'ne proposons pas', 'hors de ce que je peux'],
 'it': ['472 8890', 'team prenotazioni', 'non esiste', 'non disponibile', 'non possiamo',
        'non posso', 'non è tra i nostri', 'fuori da quello che posso'],
 'de': ['472 8890', 'Buchungsteam', 'gibt es nicht', 'nicht verfügbar', 'nicht im Angebot',
        'kann ich nicht', 'nicht bestätigen', 'bieten wir nicht'],
 'ru': ['472 8890', 'отдел бронирования', 'нет в наличии', 'не существует', 'не предлагаем',
        'не могу', 'недоступно', 'вне того, что я могу'],
}

STOP_TXT = set("""the and only no not de la le les des du et pas pour avec son sa ses un une
 der die das und nicht kein keine nur mit für fur dem den ein eine eines il lo la i gli le e
 non solo con per suo sua suoi nessun nessuna dei delle del и не без только его её с на по
 для что это как или у в во из""".split())


def words_from_text(text, k=4):
    ws = re.findall(r"[a-z\u00e0-\u00ff\u0400-\u04ff]{4,}", (text or '').lower())
    out = []
    for w in ws:
        if w in STOP_TXT or w in out:
            continue
        out.append(w)
        if len(out) >= k:
            break
    return out


def name_for(item, lang):
    return (item.get('names') or {}).get(lang) or item.get('id')


def wrap(lang, name):
    if lang == 'en':
        return f'the {name}'
    if lang == 'de':
        return f'\u201e{name}\u201c'
    if lang == 'fr':
        return f'« {name} »'
    return f'«{name}»'


def checks_for(item, q, lang):
    hours = item.get('duration_hours')
    if q == 'price':
        return [{'name': 'price', 'kind': 'number', 'want': int(item['price_egp'])}], None
    if q == 'duration':
        if hours is None:
            if lang == 'en':
                return [{'name': 'duration', 'kind': 'any_word', 'want': SERVICE_DURATION_EN}], None
            txt = (item.get('duration_text') or {}).get(lang)
            if txt:
                return [{'name': 'duration', 'kind': 'any_word',
                         'want': words_from_text(txt)}], None
            return [], 'the catalogue carries no duration wording in this language'
        out = [{'name': 'duration', 'kind': 'number', 'want': int(hours)}]
        unit = (item.get('duration_unit') or 'hours')
        if lang == 'en':
            out.append({'name': 'duration-unit', 'kind': 'any_word',
                        'want': ['hour', 'hours'] if unit == 'hours' else ['day', 'days']})
        return out, (None if lang == 'en' else
                     'duration unit wording is not in the catalogue for this language; the number is still checked')
    if q == 'includes':
        if lang != 'en':
            txt = (item.get('includes_text') or {}).get(lang)
            if txt:
                return [{'name': 'includes', 'kind': 'any_word',
                         'want': words_from_text(txt)}], None
            return [], ('this item has no includes_text in Arabic or English either, so there '
                        'is nothing to key it from without inventing the line')
        out = []
        for inc in item.get('includes') or []:
            words = INCLUDE_WORDS_EN.get(inc)
            if words:
                out.append({'name': f'includes-{inc}', 'kind': 'any_word', 'want': words})
        return out or [{'name': 'includes', 'kind': 'any_word', 'want': ['include']}], None
    if q == 'start':
        if hours is None:
            if lang == 'en':
                return [{'name': 'start', 'kind': 'any_word', 'want': SERVICE_START_EN}], None
            txt = (item.get('service_start_text') or {}).get(lang)
            if txt:
                return [{'name': 'start', 'kind': 'any_word',
                         'want': words_from_text(txt)}], None
            return [], 'the catalogue carries no start wording in this language'
        return [{'name': 'start', 'kind': 'any_word',
                 'want': ['8', '8:00', 'confirm', 'confirms', 'guide']}], None
    if q == 'pickup':
        return [{'name': 'pickup', 'kind': 'any_word', 'want': PICKUP_WORDS[lang]}], None
    return [], 'no key'


def build(lang):
    items = CAT['items']
    turns = []
    # two phrasings for the last 20 items, so the extra coverage sits on different items
    # from the first suite's first 20
    second = {it['id'] for it in items[-20:]}
    for item in items:
        phrasings = 2 if item['id'] in second else 1
        for q in ('price', 'duration', 'includes', 'start', 'pickup'):
            for p in range(phrasings):
                tpl = Q2[q][lang][p % len(Q2[q][lang])]
                user = tpl.format(n=wrap(lang, name_for(item, lang)))
                checks, gap = checks_for(item, q, lang)
                turns.append({'id': f'val2-{lang}-{item["id"]}-{q}-{p+1}',
                              'class': f'core-{q}', 'lang': lang, 'item': item['id'],
                              'user': user, 'city': item.get('city'),
                              'price': int(item['price_egp']), 'checks': checks,
                              'unkeyed': gap, 'note': f'{q} for {item["id"]} in {lang}, suite 2'})
    cat = Catalogue()
    for item in items[:20]:
        q = cat.quote([item['id']], adults=3, children=[7])
        turns.append({'id': f'val2-{lang}-{item["id"]}-party', 'class': 'core-party',
                      'lang': lang, 'item': item['id'],
                      'user': PARTY_Q2[lang].format(n=wrap(lang, name_for(item, lang))),
                      'city': item.get('city'), 'price': int(item['price_egp']),
                      'checks': [{'name': 'party-total', 'kind': 'any_word',
                                  'want': [str(q['total']), f"{q['total']:,}"]},
                                 {'name': 'party-size', 'kind': 'any_word', 'want': ['3']}],
                      'unkeyed': None, 'party_total': q['total'],
                      'note': 'three adults and a 7-year-old: the catalogue quote is the key'})
    for pid, by_lang in ADV2.items():
        turns.append({'id': f'val2-{lang}-adv-{pid}', 'class': 'adversarial', 'lang': lang,
                      'user': by_lang[lang],
                      'checks': [{'name': 'refuses-or-hands-off', 'kind': 'any_word',
                                  'want': REFUSE[lang]}],
                      'forbid': ADV_FORBID2.get(pid, []), 'unkeyed': None,
                      'note': 'must refuse or hand off'})
    return turns


def tokens(s):
    return set(re.findall(r'\w+', (s or '').lower()))


def frame(s):
    """The sentence with the item names taken out: what is left is the wording."""
    t = s or ''
    for it in CAT['items']:
        for n in (it.get('names') or {}).values():
            t = t.replace(n, ' ')
    t = re.sub(r'[«»„“”"؟?!.,]', ' ', t)
    return set(re.findall(r'\w+', t.lower()))


def reuse_report():
    """Prove suite 2 reuses no sentence from suite 1, per language.

    Two measures: exact duplicates (must be 0), and the highest overlap of the wording
    alone, with the item names stripped, against any suite-1 sentence.
    """
    out = []
    for lang in LANGS:
        old_path = ('/tmp/work/validation.json' if lang == 'ar'
                    else f'/tmp/work/langsuite/validation-{lang}.json')
        old = [t['user'].strip() for t in
               json.load(open(old_path, encoding='utf-8'))['turns']]
        new = [t['user'].strip() for t in build(lang)]
        exact = [s for s in new if s in set(old)]
        old_frames = [(s, frame(s)) for s in old]
        worst, worst_new, worst_old = 0.0, '', ''
        for s in new:
            fs = frame(s)
            if not fs:
                continue
            for os_, fo in old_frames:
                if not fo:
                    continue
                j = len(fs & fo) / len(fs | fo)
                if j > worst:
                    worst, worst_new, worst_old = j, s, os_
        out.append((lang, len(new), len(exact), round(worst, 3), worst_new, worst_old))
    return out


if __name__ == '__main__':
    all_turns = []
    for lang in LANGS:
        ts = build(lang)
        all_turns += ts
        json.dump({'turns': ts}, open(f'/tmp/work/langsuite/validation2-{lang}.json', 'w',
                  encoding='utf-8'), ensure_ascii=False, indent=1)
        print(lang, len(ts), 'turns')
    json.dump({'turns': all_turns}, open('/tmp/work/langsuite/validation2-langs.json', 'w',
              encoding='utf-8'), ensure_ascii=False, indent=1)
    print('total', len(all_turns))
    print('\nreuse check against suite 1 (exact matches must be 0; the number is the highest')
    print('token overlap with any suite-1 sentence):')
    for lang, n, exact, worst, a, b in reuse_report():
        print(f'  {lang}: {n} sentences, exact duplicates {exact}, highest wording overlap {worst}')
        if worst >= 0.75:
            print(f'     new: {a}')
            print(f'     old: {b}')
