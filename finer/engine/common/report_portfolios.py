import hashlib
import re
from decimal import Decimal


NUMBER = r'(?:\(?[-+]?\d[\d,]*(?:\.\d+)?\)?|[-–—])'
SECTION = re.compile(r'(?m)^(?:STATEMENT OF MOVEMENTS IN )?INVESTMENT PORTFOLIO[^\n]*')


def amount(value):
    value = value.strip().replace(',', '')
    if value in ('-', '–', '—'):
        return Decimal(0)
    if value.startswith('(') and value.endswith(')'):
        value = '-' + value[1:-1]
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError('Non-finite source amount')
    return result


def identity(label):
    return re.sub(r'[^a-z0-9]', '', label.casefold())


def target_name(question):
    match = re.match(r'For\s+the\s+(.+?),\s', question, re.I)
    return match.group(1).strip() if match else None


def source_rows(segment, width, offset):
    suffix = re.compile(r'^(.*?)\s{2,}(' + NUMBER + r'(?:\s+' + NUMBER + r'){' + str(width - 1) + r'})\s*$')
    rows = []
    pending = ''
    position = offset
    for raw in segment.splitlines(keepends=True):
        line = raw.rstrip('\r\n')
        match = suffix.match(line)
        if match:
            label = ' '.join((pending + ' ' + match.group(1)).split())
            pending = ''
            if not label or re.search(r'\btotal\b|net\s+(?:assets|liabilit)', label, re.I):
                position += len(raw)
                continue
            values = [amount(token) for token in match.group(2).split()]
            rows.append({'label': label, 'identity': identity(label), 'values': values,
                         'source_range': [position, position + len(line)]})
        else:
            stripped = line.strip()
            if re.search(r'[A-Z]', stripped) and stripped == stripped.upper() and not re.search(
                    r'ETF SERIES|INVESTMENT PORTFOLIO|^RMB$|^USD$|^HKD$|^UNITS$|^HOLDINGS$', stripped):
                pending = ' '.join((pending + ' ' + stripped).split())
            elif stripped:
                pending = ''
        position += len(raw)
    return rows


def portfolios(source, target):
    headers = list(SECTION.finditer(source))
    collected = {'positions': [], 'movements': [], 'dates': set(), 'currencies': set()}
    evidence_ranges = []
    target_pattern = re.compile(r'\s+'.join(re.escape(word) for word in target.split()), re.I)
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(source)
        segment = source[header.end():end]
        match = target_pattern.search(segment[:450])
        if not match:
            continue
        title = segment[:match.end()]
        if re.search(r'\n\s*(?:As at|For the period)', title, re.I):
            continue
        movements = header.group().startswith('STATEMENT OF MOVEMENTS')
        body = segment[match.end():]
        if movements and not re.search(r'Additions\s+Corporate\s+Disposals', body[:600], re.I):
            continue
        if not movements and not re.search(r'Holdings\s+Fair value\s+% of net', body[:600], re.I):
            continue
        width = 5 if movements else 3
        rows = source_rows(body, width, header.end() + match.end())
        collected['dates'].update(' '.join(value.split()).casefold() for value in re.findall(
            r'\b\d{1,2}\s+[A-Za-z]+\s+\d{4}\b', body[:600]))
        if movements:
            dates = re.search(r'\b(\d{1,2}\s+[A-Za-z]+)\s+(\d{1,2}\s+[A-Za-z]+)\s*\n', body[:600])
            years = re.search(r'(?m)^\s*(\d{4})\s+Additions[^\n]*?(\d{4})\s*$', body[:600])
            if dates and years:
                collected['dates'].update(' '.join((date + ' ' + year).split()).casefold()
                                          for date, year in zip(dates.groups(), years.groups()))
        else:
            collected['currencies'].update(re.findall(r'\b(?:RMB|CNY|USD|HKD|EUR|GBP)\b', body[:600]))
        kind = 'movements' if movements else 'positions'
        collected[kind].extend(rows)
        evidence_ranges.append([header.start(), end])
    for kind in ('positions', 'movements'):
        rows = collected[kind]
        identities = [row['identity'] for row in rows]
        if len(identities) != len(set(identities)):
            raise ValueError('Ambiguous repeated source rows in ' + kind)
    for row in collected['movements']:
        opening, additions, action, disposals, closing = row['values']
        if opening + additions + action - disposals != closing:
            raise ValueError('Movement row does not reconcile: ' + row['label'])
    return collected, evidence_ranges


def solve(public):
    question = str(public.get('question', ''))
    source = public.get('text', '')
    target = target_name(question)
    if not target or not isinstance(source, str) or len(source) < 10000 or not SECTION.search(source):
        return None
    query = question.casefold()
    positions_required = any(term in query for term in ('fair value', 'price per share', 'percentage weights', '% of net assets'))
    movements_required = any(term in query for term in ('did not hold', 'held both', 'dispose', 'disposals', 'additions'))
    try:
        data, ranges = portfolios(source, target)
    except (ValueError, ArithmeticError):
        return None
    positions, movements = data['positions'], data['movements']
    if positions_required and not positions or movements_required and not movements:
        return None
    explicit_count = re.search(r'\bits\s+(\d+)\s+holdings\b', query)
    if explicit_count and len(positions) != int(explicit_count.group(1)):
        return None
    requested_dates = [' '.join(value.split()).casefold() for value in re.findall(
        r'\b\d{1,2}\s+[A-Za-z]+\s+\d{4}\b', question)]
    if any(date not in data['dates'] for date in requested_dates):
        return None
    requested_currency = re.search(r'\bin\s+(RMB|CNY|USD|HKD|EUR|GBP)\b', question, re.I)
    currency = requested_currency.group(1).upper() if requested_currency else ''
    if currency and currency not in data['currencies']:
        return None
    selected = []
    unit = 'count'
    operation = None
    if re.search(r'sum of (?:the )?squared percentage weights', query):
        operation = 'sum_squares_percentage_points'
        selected = positions
        result = sum((row['values'][2] ** 2 for row in selected), Decimal(0))
        unit = 'percentage_points_squared'
    elif '% of net assets' in query and re.search(r'how many|number of|count', query):
        threshold = re.search(r'(more than|greater than|at least|less than|below|at most)\s+(\d+(?:\.\d+)?)\s*%', query)
        if not threshold:
            return None
        operator, numeric = threshold.groups()
        boundary = Decimal(numeric)
        compare = {'more than': lambda value: value > boundary, 'greater than': lambda value: value > boundary,
                   'at least': lambda value: value >= boundary, 'less than': lambda value: value < boundary,
                   'below': lambda value: value < boundary, 'at most': lambda value: value <= boundary}[operator]
        selected = [row for row in positions if compare(row['values'][2])]
        result = Decimal(len(selected))
        operation = 'count_percentage_threshold'
    elif 'did not hold' in query and 'fair value' in query:
        opening_dates = re.findall(r'\b\d{1,2}\s+[A-Za-z]+\s+\d{4}\b', question)
        if len(opening_dates) != 2:
            return None
        lookup = {row['identity']: row for row in movements}
        if any(row['identity'] not in lookup for row in positions):
            return None
        selected = [row for row in positions if lookup[row['identity']]['values'][0] == 0]
        result = sum((row['values'][1] for row in selected), Decimal(0))
        unit = currency
        operation = 'join_opening_zero_sum_fair_value'
    elif 'median' in query and 'fair value' in query:
        selected = positions
        values = sorted(row['values'][1] for row in selected)
        if not values:
            return None
        middle = len(values) // 2
        result = values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2
        unit = currency
        operation = 'median_fair_value'
    elif 'held both' in query and 'additions' in query and 'disposals' in query and re.search(r'larger|greater', query):
        selected = [row for row in movements if row['values'][0] > 0 and row['values'][4] > 0 and row['values'][1] > row['values'][3]]
        result = Decimal(len(selected))
        operation = 'count_continuing_net_additions'
    elif re.search(r'how many units in total|total (?:units )?disposals', query) and re.search(r'dispose|disposals', query):
        selected = movements
        result = sum((row['values'][3] for row in selected), Decimal(0))
        unit = 'units'
        operation = 'sum_all_disposals_including_closed_positions'
    elif 'highest' in query and 'price per share' in query:
        selected = [row for row in positions if row['values'][0] > 0]
        if not selected:
            return None
        result = max(row['values'][1] / row['values'][0] for row in selected)
        unit = currency
        operation = 'max_fair_value_per_share'
    else:
        return None
    return {'answer': int(result) if result == result.to_integral() else float(result), 'unit': unit,
            'reasoning': f'Parsed all continuation pages for {target}; executed {operation} over {len(selected)} matched rows without intermediate rounding.',
            'audit': {'target': target, 'operation': operation, 'positions_rows': len(positions),
                      'movements_rows': len(movements), 'matched_rows': len(selected),
                      'matched_labels': [row['label'] for row in selected], 'result': str(result),
                      'source_character_ranges': ranges, 'source_sha256': hashlib.sha256(source.encode()).hexdigest()}}
