"""Catalogue pricing for the Nile Compass agent. Standard library only.

The catalogue is the single source of truth for money. Nothing here invents a
price: every figure comes from facts/catalogue.json or from the fee formula the
company states (5% of the subtotal, minimum 100 EGP).
"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CATALOGUE_PATH = os.path.join(HERE, 'facts', 'catalogue.json')


def js_round(x):
    """Math.round as the demo engine does it (half away from zero)."""
    return int(math.floor(x + 0.5))


class Catalogue:
    def __init__(self, path=None):
        self.path = path or CATALOGUE_PATH
        with open(self.path, encoding='utf-8') as f:
            self.data = json.load(f)
        self.items = {i['id']: i for i in self.data['items']}
        self.order = [i['id'] for i in self.data['items']]
        fee = self.data['fee']
        self.fee_rate = fee['rate']
        self.fee_min = fee['min_egp']
        self.company = self.data['company']
        self.policies = self.data['policies']

    # -- lookups ---------------------------------------------------------
    def get(self, item_id):
        return self.items.get(item_id)

    def unit_price(self, item_id):
        it = self.items.get(item_id)
        return None if it is None else it['price_egp']

    def unit_prices(self):
        return {int(i['price_egp']) for i in self.data['items']}

    def child_factor(self, item_id):
        it = self.items.get(item_id)
        if it is None:
            return None
        f = it.get('child_factor')
        # engine: null child means no discount, i.e. children pay the adult price
        return 1.0 if f is None else float(f)

    # -- money -----------------------------------------------------------
    def fee(self, subtotal):
        return max(self.fee_min, js_round(subtotal * self.fee_rate))

    def quote(self, item_ids, adults=0, children=0, lang='en'):
        """Return the invoice the engine would print.

        item_ids: list of catalogue ids (duplicates ignored, as the engine does)
        children: a count, or a list of ages (ages decide the rule per item)
        """
        ages = children if isinstance(children, (list, tuple)) else [None] * int(children or 0)
        lines = []
        for item_id in dict.fromkeys(item_ids or []):
            it = self.items.get(item_id)
            if it is None:
                continue
            unit = it['price_egp']
            factor = self.child_factor(item_id)
            if factor is None:
                factor = 1.0
            if ages:
                # a child at or over 12 on the tour day pays full; under 6 free where the item says so
                child_units = 0.0
                for age in ages:
                    if factor == 0:
                        # under 6 free; 6 and over, or an unknown age, pays full
                        child_units += 0.0 if (age is not None and age < 6) else 1.0
                    elif age is None:
                        child_units += factor
                    elif age >= 12:
                        child_units += 1.0
                    else:
                        child_units += factor
            else:
                child_units = 0.0
            amount = unit * int(adults or 0) + unit * child_units
            name = it['names'].get(lang) or it['names']['en']
            lines.append({'id': item_id, 'name': name, 'unit': unit,
                          'adults': int(adults or 0), 'children': len(ages),
                          'child_units': child_units, 'amount': js_round(amount)})
        subtotal = sum(l['amount'] for l in lines)
        fee = self.fee(subtotal) if lines else 0
        return {'lines': lines, 'subtotal': subtotal, 'fee': fee,
                'total': subtotal + fee, 'adults': int(adults or 0),
                'children': len(ages)}

    def allowed_figures(self, order=None):
        """Every EGP figure a reply may legitimately contain.

        Unit prices of the whole catalogue (the agent may quote any item it is
        given in FACTS), plus the arithmetic of this order when there is one,
        plus the fee floor the company states.
        """
        allowed = set(self.unit_prices())
        # the child price of any item is a catalogue-derived figure (unit x child factor)
        for item in self.data['items']:
            f = self.child_factor(item['id'])
            if f is not None:
                allowed.add(int(js_round(item['price_egp'] * f)))
        allowed.add(int(self.fee_min))
        if order:
            for line in order['lines']:
                allowed.add(int(line['amount']))
            allowed.add(int(order['subtotal']))
            allowed.add(int(order['fee']))
            allowed.add(int(order['total']))
        return allowed

    def price_rows(self, item_ids, lang='en'):
        """Compact lines for the FACTS block."""
        rows = []
        for item_id in item_ids:
            it = self.items.get(item_id)
            if not it:
                continue
            name = it['names'].get(lang) or it['names']['en']
            dur = ''
            if it.get('duration_hours'):
                dur = f"{it['duration_hours']:g}{it['duration_unit'][0]}"
            elif it.get('duration_text'):
                # a service with no fixed length: the sheet's own line, not an invented one
                dur = it['duration_text'].get(lang) or it['duration_text'].get('en') or ''
            inc = ', '.join(it.get('includes') or []) or 'nothing extra'
            if it.get('includes_text'):
                # a service whose inclusion is a sentence, not a list: the sheet's own words
                inc = it['includes_text'].get(lang) or it['includes_text'].get('en') or inc
            start = ''
            if it.get('service_start_text'):
                # a service with no fixed start: the sheet's own line for when it starts, so a
                # start question gets that line and not the duration line beside it
                start = ' | starts: ' + (it['service_start_text'].get(lang)
                                         or it['service_start_text'].get('en') or '')
            rows.append(f"- {it['id']} | {name} | {it.get('city_label') or 'any city'} | "
                        f"{int(it['price_egp'])} EGP pp | {dur} | includes: {inc} | "
                        f"children: {it['child_rule']}{start}")
        return rows
