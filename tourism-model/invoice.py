#!/usr/bin/env python3
"""The invoice, written from the order the code computed, never from the model.

When the model's own wording of an invoice carries a figure that is not the
order's, the client still gets the invoice: this text is built from the lines in
pricing.Catalogue.quote, so the subtotal, the fee and the total are the ones the
catalogue produced.

    from invoice import text
    print(text(cat.quote(['pkg_nile_cruise'], 2, [], 'ar'), 'ar'))
"""
LABELS = {
    'ar': {
        'head': 'تم تسجيل الحجز:',
        'head_quote': 'السعر لعددكم:',
        'child': 'أطفال',
        'subtotal': 'المجموع الفرعي: {x} جنيه',
        'fee': 'رسوم الخدمة (5%، بحد أدنى 100 جنيه): {x} جنيه',
        'total': 'الإجمالي: {x} جنيه',
        'ask': 'تحب أأكد الحجز؟',
    },
    'en': {
        'head': 'Booking noted:',
        'head_quote': 'Price for your party:',
        'child': 'children',
        'subtotal': 'Subtotal: {x} EGP',
        'fee': 'Service fee (5%, minimum 100 EGP): {x} EGP',
        'total': 'Total: {x} EGP',
        'ask': 'Shall I confirm the booking?',
    },
    'fr': {
        'head': 'Réservation enregistrée :',
        'head_quote': 'Prix pour votre groupe :',
        'child': 'enfants',
        'subtotal': 'Sous-total : {x} EGP',
        'fee': 'Frais de service (5 %, minimum 100 EGP) : {x} EGP',
        'total': 'Total : {x} EGP',
        'ask': 'Souhaitez-vous que je confirme la réservation ?',
    },
    'it': {
        'head': 'Prenotazione registrata:',
        'head_quote': 'Prezzo per il vostro gruppo:',
        'child': 'bambini',
        'subtotal': 'Subtotale: {x} EGP',
        'fee': 'Costo del servizio (5%, minimo 100 EGP): {x} EGP',
        'total': 'Totale: {x} EGP',
        'ask': 'Vuole che confermi la prenotazione?',
    },
    'de': {
        'head': 'Buchung erfasst:',
        'head_quote': 'Preis für Ihre Gruppe:',
        'child': 'Kinder',
        'subtotal': 'Zwischensumme: {x} EGP',
        'fee': 'Servicegebühr (5 %, mindestens 100 EGP): {x} EGP',
        'total': 'Gesamt: {x} EGP',
        'ask': 'Soll ich die Buchung bestätigen?',
    },
    'ru': {
        'head': 'Бронирование принято:',
        'head_quote': 'Цена для вашей группы:',
        'child': 'детей',
        'subtotal': 'Промежуточный итог: {x} EGP',
        'fee': 'Сервисный сбор (5%, минимум 100 EGP): {x} EGP',
        'total': 'Итого: {x} EGP',
        'ask': 'Подтвердить бронирование?',
    },
}

CURRENCY = {'ar': 'جنيه'}



# A quote for a party is read by a person, not pasted into a ledger. Measured 23 Dec: the
# client got "Price for your party: - Abu Simbel day trip: 900 × 3 + 0.5 children = 3150
# EGP Subtotal: 3150 EGP Service fee (5%, minimum 100 EGP): 158 EGP Total: 3308 EGP Shall I
# confirm the booking?" The figures were right and the sentence was not.
PARTY = {
    'en': {'adult1': 'adult', 'adults': 'adults', 'child1': 'child', 'children': 'children',
           'head': 'For {a} and {c}:', 'head_one': 'For {a}:', 'item': '{name} comes to {amount} {cur}',
           'tail': 'plus the {fee} {cur} service fee, so {total} {cur} in total.',
           'ask': 'Want me to book it?'},
    'ar': {'adult1': 'فرد', 'adults': 'أفراد', 'child1': 'طفل', 'children': 'أطفال',
           'head': 'لـ {a} و{c}:', 'head_one': 'لـ {a}:', 'item': '{name} بتبقى {amount} {cur}',
           'tail': 'وزيها {fee} {cur} رسوم خدمة، يبقى الإجمالي {total} {cur}.',
           'ask': 'تحب أحجز؟'},
    'fr': {'adult1': 'adulte', 'adults': 'adultes', 'child1': 'enfant', 'children': 'enfants',
           'head': 'Pour {a} et {c} :', 'head_one': 'Pour {a} :', 'item': '{name} revient à {amount} {cur}',
           'tail': 'plus {fee} {cur} de frais de service, soit {total} {cur} au total.',
           'ask': 'Je réserve ?'},
    'it': {'adult1': 'adulto', 'adults': 'adulti', 'child1': 'bambino', 'children': 'bambini',
           'head': 'Per {a} e {c}:', 'head_one': 'Per {a}:', 'item': '{name} viene {amount} {cur}',
           'tail': 'più {fee} {cur} di costo del servizio, quindi {total} {cur} in totale.',
           'ask': 'Vuole che prenoti?'},
    'de': {'adult1': 'Erwachsenen', 'adults': 'Erwachsene', 'child1': 'Kind', 'children': 'Kinder',
           'head': 'Für {a} und {c}:', 'head_one': 'Für {a}:', 'item': '{name} kostet {amount} {cur}',
           'tail': 'dazu {fee} {cur} Servicegebühr, also {total} {cur} insgesamt.',
           'ask': 'Soll ich buchen?'},
    'ru': {'adult1': 'взрослого', 'adults': 'взрослых', 'child1': 'ребёнка', 'children': 'детей',
           'head': 'Для {a} и {c}:', 'head_one': 'Для {a}:', 'item': '{name} — {amount} {cur}',
           'tail': 'плюс {fee} {cur} сервисный сбор, итого {total} {cur}.',
           'ask': 'Забронировать?'},
}


def party_text(order, lang='en'):
    """A party quote written as a sentence, with the catalogue's own figures."""
    lab = PARTY.get(lang) or PARTY['en']
    cur = CURRENCY.get(lang, 'EGP')
    adults = order.get('adults') or 0
    children = order.get('children') or 0
    a = '%d %s' % (adults, lab['adult1'] if adults == 1 else lab['adults'])
    c = '%d %s' % (children, lab['child1'] if children == 1 else lab['children'])
    # one person with no children is still a person reading a price, so the sentence
    # drops the child half instead of saying "and 0 children"
    if children:
        head = lab['head'].format(a=a, c=c)
    else:
        head = lab['head_one'].format(a=a)
    items = '; '.join(lab['item'].format(name=l['name'], amount=l['amount'], cur=cur)
                      for l in order['lines'])
    tail = lab['tail'].format(fee=order['fee'], total=order['total'], cur=cur)
    return '%s %s, %s %s' % (head, items, tail, lab['ask'])


def text(order, lang='en', quote=False):
    """The invoice for one order, in the client's language.

    quote=True when nothing has been booked: the client asked what a party costs, so the
    lines are a price for that party, not a booking that then asks to be confirmed.
    """
    if quote and (order.get('adults') or order.get('children')):
        # a quote is a sentence for a person, not a ledger line - one adult as much as a
        # party of five
        return party_text(order, lang)
    lab = LABELS.get(lang) or LABELS['en']
    cur = CURRENCY.get(lang, 'EGP')
    lines = [lab['head_quote'] if quote else lab['head']]
    for line in order['lines']:
        qty = '%s' % line['adults']
        if line.get('child_units'):
            qty += ' + %g %s' % (line['child_units'], lab['child'])
        lines.append('- %s: %s × %s = %s %s' % (line['name'], line['unit'], qty,
                                                line['amount'], cur))
    lines.append(lab['subtotal'].format(x=order['subtotal']))
    lines.append(lab['fee'].format(x=order['fee']))
    lines.append(lab['total'].format(x=order['total']))
    lines.append(lab['ask'])
    return '\n'.join(lines)


if __name__ == '__main__':
    from pricing import Catalogue
    cat = Catalogue()
    print(text(cat.quote(['pkg_nile_cruise'], 2, [], 'ar'), 'ar'))
