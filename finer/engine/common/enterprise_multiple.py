import re
from decimal import Decimal, ROUND_HALF_UP, localcontext

import corporate_metrics


def solve(source):
    question = re.search(r'###\s*<(?:User Question|用户问题)>\s*\n(.*?)(?=\n\s*###|\Z)', source, re.I | re.S)
    formulas = re.search(r'###\s*<(?:Formula List|公式列表)>\s*\n(.*?)(?=\n\s*###|\Z)', source, re.I | re.S)
    if question is None or formulas is None:
        return None
    query = question.group(1)
    if not re.search(r'enterprise\s+multiple|企业倍数|企业价值倍数|EV\s*/\s*EBIT\b', query, re.I):
        return None
    if re.search(r'假设|假定|如果|若|assuming|suppose|\bif\b|quarter|季度|\bEBITDA\b', query, re.I):
        return None
    definition = next((line for line in formulas.group(1).splitlines() if re.search(r'enterprise\s+multiple|企业倍数|企业价值倍数', line, re.I)), '')
    if not re.search(r'enterprise\s+value|企业价值|\bEV\b', definition, re.I) or not re.search(r'\bEBIT\b|息税前利润', definition, re.I):
        return None
    if not re.search(r'\\frac|/', definition) or re.search(r'\bEBITDA\b|\+|\*|\^|%', definition, re.I):
        return None
    years = set(re.findall(r'(?:19|20)\d{2}', query))
    if len(years) != 1:
        return None
    year = next(iter(years))
    date_pattern = year + r'(?:-12-31|1231|年\s*12月\s*31日)'
    annual_pattern = year + r'\s*(?:Annual\s*Report|年报|年末|年度)'
    if not re.search(date_pattern + '|' + annual_pattern + r'|December\s+31,?\s*' + year, query, re.I):
        return None
    normalized_query = corporate_metrics.normalize(query)
    header = []
    entries = {}
    entities = set()
    lines = source.splitlines()
    for position, line in enumerate(lines):
        if not line.strip().startswith('|') or not line.strip().endswith('|'):
            header = []
            continue
        cells = [cell.strip() for cell in line.strip()[1:-1].split('|')]
        if all(re.fullmatch(r':?\s*-{2,}\s*:?', cell) for cell in cells):
            continue
        if position + 1 < len(lines) and re.fullmatch(r'\s*\|[\s:|\-]+\|\s*', lines[position + 1]):
            header = cells
            continue
        if not header or len(header) != len(cells):
            continue
        identities = tuple(corporate_metrics.normalize(cell) for column, cell in zip(header, cells)
                           if corporate_metrics.normalize(column) in ('stockname', 'stockcode', '股票简称', '股票代码'))
        if not any(len(identity) >= 3 and identity in normalized_query for identity in identities):
            continue
        entities.add(identities)
        for column, cell in zip(header, cells):
            compact = corporate_metrics.normalize(column)
            if re.search(r'季度|quarter|\bq[1-4]\b|EBITDA', column, re.I):
                continue
            field = 'ev' if re.match(r'enterprisevalue|企业价值', compact) else 'ebit' if re.match(r'ebit|earningsbeforeinterestandtaxes|息税前利润', compact) else None
            if field is None:
                continue
            if set(re.findall(r'(?:19|20)\d{2}', column)) != {year}:
                continue
            dates = re.findall(r'(?:19|20)\d{2}-\d{2}-\d{2}|(?:19|20)\d{6}', column)
            if field == 'ev' and dates != [year + '-12-31'] and dates != [year + '1231']:
                continue
            if field == 'ebit' and not re.search(annual_pattern + '|' + date_pattern, column, re.I):
                continue
            try:
                amount, currency = corporate_metrics.source_value(cell, column)
            except (ValueError, ArithmeticError):
                return None
            entry = {'field': field, 'amount': amount, 'currency': currency, 'column': column, 'quote': cell, 'entity': identities}
            if field in entries and (entries[field]['amount'], entries[field]['currency']) != (amount, currency):
                return None
            entries[field] = entry
    if len(entities) != 1 or set(entries) != {'ev', 'ebit'} or entries['ebit']['amount'] == 0:
        return None
    currencies = {entry['currency'] for entry in entries.values()}
    if len(currencies) > 1:
        return None
    with localcontext() as context:
        context.prec = 40
        result = entries['ev']['amount'] / entries['ebit']['amount']
        if not result.is_finite() or abs(result) > 10 ** 60:
            return None
        answer = format(result.quantize(Decimal('0.0001'), rounding=ROUND_HALF_UP), 'f').rstrip('0').rstrip('.') if result else '0'
    return {'answer': answer, 'source_inputs': [{**entry, 'amount': str(entry['amount'])} for entry in entries.values()],
            'expression': 'enterprise_value / EBIT', 'period': year + '-12-31', 'result': str(result)}
