import json
import re
from decimal import Decimal


YEAR = r'(?:19|20)\d{2}'
UNITS = {'thousand': Decimal(1000), 'million': Decimal(1000000), 'billion': Decimal(1000000000)}
AMOUNT = re.compile(r'\$\s*([-+]?\d[\d,]*(?:\.\d+)?)\s+(thousand|million|billion)\b', re.I)
YEAR_LIST = r'(?:december\s+31\s*,?\s*)?' + YEAR + r'(?:\s*(?:,\s*(?:and\s+)?|and\s+)' + YEAR + r'){1,7}'
AMOUNT_LIST = r'\$\s*[-+]?\d[\d,]*(?:\.\d+)?\s+(?:thousand|million|billion)(?:\s*(?:,\s*(?:and\s+)?|and\s+)\$\s*[-+]?\d[\d,]*(?:\.\d+)?\s+(?:thousand|million|billion)){1,7}'
SERIES = [
    re.compile(r'(?P<label>[a-z][a-z &()\-]{3,100}?)\s+(?:was|were)\s+(?P<amounts>' + AMOUNT_LIST +
               r')\s+for\s+the\s+years?\s+ended\s+(?P<years>' + YEAR_LIST + r')\s*,?\s*respectively\b', re.I),
    re.compile(r'(?P<label>[a-z][a-z &()\-]{3,100}?)\s+for\s+the\s+years?\s+ended\s+(?P<years>' + YEAR_LIST +
               r')\s*,?\s*(?:was|were)\s+[^$\n]{0,100}?(?P<amounts>' + AMOUNT_LIST + r')\s*,?\s*computed\s+by\s+applying\b', re.I),
]


def normalized(value):
    return ' '.join(re.findall(r'[a-z0-9]+', str(value).casefold()))


def number_text(value):
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def question_years(question):
    months = r'january|february|march|april|may|june|july|august|september|october|november|december'
    text = re.sub(r'\b(' + months + r')\s+(\d{1,2})(' + YEAR + r')\b', r'\1 \2 \3', question, flags=re.I)
    return text, set(re.findall(r'\b' + YEAR + r'\b', text))


def series(public):
    text = public.get('text', '')
    if not isinstance(text, str) or len(text) > 1000000:
        return []
    try:
        document = json.loads(text)
    except (ValueError, TypeError):
        document = None
    if isinstance(document, dict):
        text = '\n'.join(str(item) for key in ('pre_text', 'post_text')
                         if isinstance(document.get(key), list) for item in document[key])
    results = []
    for pattern in SERIES:
        for match in pattern.finditer(text):
            years = re.findall(YEAR, match['years'])
            amounts = list(AMOUNT.finditer(match['amounts']))
            if len(years) != len(amounts) or len(set(years)) != len(years):
                continue
            units = {amount[2].casefold() for amount in amounts}
            if len(units) != 1:
                continue
            results.append({'label': match['label'].strip(), 'unit': next(iter(units)),
                            'values': {year: Decimal(amount[1].replace(',', '')) for year, amount in zip(years, amounts)},
                            'quote': match[0]})
    return results


def range_plan(public):
    question, years = question_years(str(public.get('question', '')))
    if not re.search(r'\b(?:total|sum|combined|average|mean)\b', question, re.I):
        return None
    if re.search(r'\b(?:percent(?:age)?|ratio|portion|proportion|fraction|weighted|change|growth|increase|decrease|excluding|adjusted)\b', question, re.I):
        return None
    interval = re.search(r'\b(?:from|between)\b[^?\n]{0,45}?(' + YEAR + r')\s+(?:to|through|and)\s+(' + YEAR + r')\b', question, re.I)
    if interval is None or years != set(interval.groups()):
        return None
    beginning, ending = sorted(map(int, interval.groups()))
    if beginning == ending or ending - beginning > 7:
        return None
    requested = [str(year) for year in range(beginning, ending + 1)]
    candidates = []
    query = ' ' + normalized(question) + ' '
    for source in series(public):
        label = re.sub(r'\s+(?:expense|expenses|cost|costs)$', '', normalized(source['label']))
        if len(label.split()) < 2 or ' ' + label + ' ' not in query or any(year not in source['values'] for year in requested):
            continue
        target = re.search(r'\bin\s+(thousand|million|billion)s?\b', question, re.I)
        target_unit = target[1].casefold() if target else source['unit']
        values = [source['values'][year] * UNITS[source['unit']] / UNITS[target_unit] for year in requested]
        program = 'add(' + number_text(values[0]) + ', ' + number_text(values[1]) + ')'
        for value in values[2:]:
            program += ', add(#' + str(program.count('), ')) + ', ' + number_text(value) + ')'
        operation = 'sum'
        if re.search(r'\b(?:average|mean)\b', question, re.I):
            program += ', divide(#' + str(program.count('), ')) + ', ' + str(len(values)) + ')'
            operation = 'mean'
        candidates.append({'program': program, 'operation': operation, 'unit': target_unit,
                           'years': requested, 'source_quote': source['quote'], 'source_label': source['label'],
                           'source_values': [number_text(value) for value in values]})
    return candidates[0] if len(candidates) == 1 else None


def numeric_leaves(program, parse_number, parse_steps):
    values = set()
    for operation, left, right in parse_steps(program):
        if operation.startswith('table_'):
            continue
        for operand in (left, right):
            if not isinstance(operand, str) or operand.startswith('#'):
                continue
            try:
                values.add(Decimal(-1) if operand == 'const_m1' else parse_number(operand.removeprefix('const_')))
            except (ValueError, ArithmeticError):
                pass
    return values


def tax_plan(public):
    question, years = question_years(str(public.get('question', '')))
    if len(years) != 1 or not re.search(r'\bincome before(?: income)? tax(?:es)?\b', normalized(question)):
        return None
    if re.search(r'\b(?:percent(?:age)?|ratio|growth|change|average|net income|yuan|cny|eur|usd)\b', question, re.I):
        return None
    if not re.fullmatch(r'\s*(?:what\s+(?:is|was)|calculate|compute)\s+(?:the\s+)?income\s+before(?:\s+income)?\s+tax(?:es)?\s+'
                        r'(?:in|for)\s+(?:fiscal\s+(?:year\s+)?)?' + YEAR +
                        r'(?:\s+in\s+(?:thousands?|millions?|billions?|dollars))?\s*\??\s*', question, re.I):
        return None
    text = public.get('text', '')
    if not isinstance(text, str) or len(text) > 1000000:
        return None
    try:
        document = json.loads(text)
    except (ValueError, TypeError):
        document = None
    if isinstance(document, dict):
        text = '\n'.join(str(item) for key in ('pre_text', 'post_text')
                         if isinstance(document.get(key), list) for item in document[key])
    year = next(iter(years))
    candidates = []
    for source in series(public):
        if year not in source['values'] or 'income tax expense' not in normalized(source['label']) or not source['quote'].casefold().endswith('computed by applying'):
            continue
        start = text.find(source['quote'])
        context = text[start + len(source['quote']):start + len(source['quote']) + 400]
        if not re.search(r'\bstatutory\b', context, re.I) or not re.search(r'\bto\s+income\s+before(?:\s+income)?\s+tax(?:es)?\b', context, re.I):
            continue
        rates = {Decimal(match[1]) / 100 for match in re.finditer(r'\btax\s+rate\s+of\s+(\d+(?:\.\d+)?)\s*%', context, re.I)}
        if len(rates) != 1 or not 0 < next(iter(rates)) <= 1:
            continue
        rate = next(iter(rates))
        unit = re.search(r'\bin\s+(thousand|million|billion)s?\b|\bin\s+dollars\b', question, re.I)
        target_unit = source['unit'] if unit is None else unit[1].casefold() if unit[1] else 'base'
        factor = UNITS[source['unit']] / (UNITS[target_unit] if target_unit in UNITS else 1)
        program = 'divide(' + number_text(source['values'][year]) + ', ' + number_text(rate) + ')'
        if factor != 1:
            program += ', multiply(#0, ' + number_text(factor) + ')'
        candidates.append({'program': program, 'operation': 'income_before_statutory_tax', 'year': year,
                           'unit': target_unit, 'tax_base_amount': number_text(source['values'][year]),
                           'statutory_tax_rate_fraction': number_text(rate),
                           'source_quote': source['quote'] + context,
                           'source_year_and_tax_base_alignment_checked': True})
    return candidates[0] if len(candidates) == 1 else None


def revision_errors(initial, revised, public, parse_number, parse_steps):
    question, years = question_years(str(public.get('question', '')))
    if len(years) != 1:
        return []
    year = next(iter(years))
    before = numeric_leaves(initial['program'], parse_number, parse_steps)
    after = numeric_leaves(revised['program'], parse_number, parse_steps)
    candidates = [source for source in series(public) if year in source['values'] and
                  before & set(source['values'].values()) and after & set(source['values'].values())]
    if len(candidates) != 1:
        return []
    source = candidates[0]
    selected = source['values'][year]
    other_years = set(source['values'].values()) - {selected}
    errors = []
    if after & other_years and selected not in after:
        errors.append('Review changed a source-aligned amount to another year; requested ' + year)
    if selected in before and selected in after:
        target = re.search(r'\bin\s+(thousand|million|billion)s?\b|\bin\s+(?:dollars|usd|yuan|cny)\b', question, re.I)
        factor = Decimal(1) if target is None else UNITS[source['unit']] / (UNITS[target[1].casefold()] if target[1] else 1)
        try:
            old, new = Decimal(initial['answer']), Decimal(revised['answer'])
            if old and new / old in set(UNITS.values()) | {1 / amount for amount in UNITS.values()} and new / old != factor:
                errors.append('Review changed the source monetary display unit without the requested conversion')
        except (ValueError, ArithmeticError):
            pass
    return errors
