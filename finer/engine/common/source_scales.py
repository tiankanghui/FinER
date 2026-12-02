import json
import re
from decimal import Decimal, localcontext


def scope(public):
    query = str(public.get('question', ''))
    if not public.get('images') or public.get('tables') or str(public.get('text', '')).strip():
        return None
    if re.search(r'percent|percentage|growth rate|exchange rate|weighted', query, re.I):
        return None
    years = sorted(set(re.findall(r'\b(?:19|20)\d{2}\b', query)))
    if not 2 <= len(years) <= 6:
        return None
    if re.search(r'what (?:is|was) the average\b', query, re.I):
        interval = re.search(r'from\s+((?:19|20)\d{2})\s+to\s+((?:19|20)\d{2})', query, re.I)
        if interval and re.search(r'(?:across|over).*?(?:year|period)', query, re.I):
            start, end = int(interval[1]), int(interval[2])
            if not 1 <= end - start <= 5:
                return None
            years = [str(year) for year in range(start, end + 1)]
        return {'operation': 'mean', 'years': years, 'question': query}
    interval = re.search(r'how much did .+? decrease(?: by)? from\s+((?:19|20)\d{2})\s+to\s+((?:19|20)\d{2})', query, re.I)
    if interval and len(years) == 2 and interval[1] != interval[2]:
        return {'operation': 'decrease', 'years': [interval[1], interval[2]], 'question': query}
    return None


def parse_number(raw):
    if type(raw) not in (str, int, float):
        raise ValueError('Source values must be numeric strings or numbers')
    text = str(raw).strip()
    if text.startswith('(') and text.endswith(')'):
        text = '-' + text[1:-1].strip()
    if not re.fullmatch(r'[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?', text):
        raise ValueError('Use a single source number, not an expression or malformed thousands grouping')
    value = Decimal(text.replace(',', ''))
    if not value.is_finite() or abs(value) > Decimal('1e60'):
        raise ValueError('Source values must be finite and bounded')
    return value


def scale_from_quote(quote):
    if not isinstance(quote, str) or not quote.strip():
        raise ValueError('Provide the exact unit/header quotation')
    text = quote.casefold().strip()
    words = re.findall(r'\b(thousands?|millions?|billions?)\b', text)
    if words:
        scales = {word.rstrip('s') for word in words}
        if len(scales) == 1:
            return scales.pop()
        raise ValueError('Unit quotation contains contradictory magnitudes')
    abbreviated = re.fullmatch(r'\(?\s*(?:€|£|\$|us\$|hk\$|eur|usd|gbp)\s*(m|bn|000)\s*\)?', text)
    if abbreviated:
        return {'m': 'million', 'bn': 'billion', '000': 'thousand'}[abbreviated[1]]
    if re.search(r'per (?:share|unit)|\b(?:dollars|euros|pounds)\b|^[€£$]$', text):
        return ''
    raise ValueError('Unrecognized source unit; do not guess thousand versus million')


def number_text(value):
    rendered = format(value, 'f')
    return rendered.rstrip('0').rstrip('.') if '.' in rendered else rendered


def compute(plan, policy):
    if not isinstance(plan, dict):
        raise ValueError('Return the complete source extraction object')
    quote = plan.get('direct_quote')
    if quote and policy['operation'] == 'decrease':
        if not isinstance(quote, str) or any(year not in quote for year in policy['years']):
            raise ValueError('Direct decrease quotation must identify both requested years')
        matched = re.search(r'\bdecreased?\s+(?:by\s+)?[€£$]?\s*([-+]?\d[\d,]*(?:\.\d+)?)\s+(thousands?|millions?|billions?)\b', quote, re.I)
        if not matched:
            raise ValueError('Direct quotation must explicitly state a scaled decrease, not a model-computed amount')
        amount = parse_number(matched[1])
        scale = scale_from_quote(matched[2])
        return {'answer': number_text(amount), 'scale': scale}, {'direct_quote': quote, 'result': number_text(amount), 'unit_hint': scale}
    rows = plan.get('observations')
    if not isinstance(rows, list) or len(rows) != len(policy['years']) or any(not isinstance(row, dict) for row in rows):
        raise ValueError('Read exactly one observation for every requested year')
    if {row.get('year') for row in rows} != set(policy['years']):
        raise ValueError('Missing, duplicate or out-of-period source observations')
    factors = {'': Decimal(1), 'thousand': Decimal(1000), 'million': Decimal(1000000), 'billion': Decimal(1000000000)}
    indexed, audit = {}, []
    for row in rows:
        amount = parse_number(row.get('value'))
        scale = scale_from_quote(row.get('unit_source'))
        evidence = row.get('quote')
        if not isinstance(evidence, str) or not evidence.strip():
            raise ValueError('Quote the requested source row and year column')
        source_numbers = re.findall(r'\([-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\)|[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?', evidence)
        if amount not in [parse_number(raw) for raw in source_numbers]:
            raise ValueError('Extracted value is absent from the provided source quotation')
        indexed[row['year']] = (amount * factors[scale], scale)
        audit.append({'year': row['year'], 'displayed_value': number_text(amount), 'scale': scale,
                      'quote': evidence, 'unit_source': row['unit_source']})
    scale = indexed[policy['years'][0]][1]
    with localcontext() as context:
        context.prec = 40
        operands = [indexed[year][0] / factors[scale] for year in policy['years']]
        if policy['operation'] == 'mean':
            amount = sum(operands, Decimal(0)) / len(operands)
            expression = '(' + '+'.join(number_text(value) for value in operands) + ')/' + str(len(operands))
        else:
            amount = operands[0] - operands[1]
            expression = '(' + number_text(operands[0]) + ')-(' + number_text(operands[1]) + ')'
    return {'answer': number_text(amount), 'scale': scale}, {'observations': audit, 'result': number_text(amount),
                                                           'expression': expression, 'unit_hint': scale}


def solve(public, original, sdk, planning_messages, request, native_objects):
    policy = scope(public)
    stage = ('INTERNAL SOURCE-BOUND YEAR AND SCALE EXTRACTION, not final answering. Read the provided report page. '
             'Identify the exact requested financial row and year columns. Return JSON '
             '{"direct_quote":"","observations":[{"year":"requested year","value":"number exactly as printed",'
             '"unit_source":"exact table header/unit quotation, e.g. €m or in thousands",'
             '"quote":"short exact row quotation containing the extracted number and its year"}]}. '
             'Include EVERY requested year once. Keep thousands separators inside the value string, never create arithmetic '
             'expressions or compute the mean/change yourself. Preserve the source column scale; €m means million, not thousand. '
             'For a decrease explicitly stated in prose, return that exact full sentence in direct_quote and empty observations. '
             'Do not multiply a displayed amount into base units and retain the original scale label. All arithmetic and unit conversion are performed by a local tool. '
             'If the evidence is missing or ambiguous, leave the relevant extraction empty rather than guessing.')
    messages = planning_messages(original, stage)
    messages.append({'role': 'user', 'content': 'Requested operation and years, not source readings: ' + json.dumps(policy)})
    for attempt in range(2):
        response = request(sdk, messages, 'source_scale_extraction' if attempt == 0 else 'source_scale_repair', 8192 if attempt == 0 else 4096)
        if response.get('error'):
            return None
        candidates = native_objects(response.get('content', ''))
        plan = next((value for value in reversed(candidates) if 'observations' in value or 'direct_quote' in value), None)
        try:
            value, audit = compute(plan, policy)
            sdk.note({'tool': 'source_scaled_arithmetic_calculator', 'policy': policy, **audit,
                      'source_readings_not_independently_verified': True, 'private_labels_used': False})
            return value, audit
        except (ValueError, TypeError, ArithmeticError, KeyError) as exception:
            sdk.note({'tool': 'source_scaled_arithmetic_calculator', 'error': str(exception)})
            messages.extend([{'role': 'assistant', 'content': response.get('content', '')},
                             {'role': 'user', 'content': 'Repair the source extraction from the original page: ' + str(exception)}])
    return None
