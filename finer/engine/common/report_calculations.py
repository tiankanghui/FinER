import re
from decimal import Decimal, InvalidOperation, localcontext


YEAR = r'(?:19|20)\d{2}'
CHANGE = re.compile(
    r'\s*(?:what\s+(?:is|was)|calculate|compute)\s+(?:the\s+)?'
    r'(?:percent(?:age)?\s+change|growth\s+rate)\s+(?:in|of)\s+'
    r'(?P<label>.+?)\s+(?:between\s+(?P<left>' + YEAR + r')\s+and\s+(?P<right>' + YEAR + r')'
    r'|from\s+(?P<start>' + YEAR + r')\s+to\s+(?P<end>' + YEAR + r'))\s*\??\s*', re.I)
YEAR_HEADER = re.compile(r'\s*(?:FY\s*)?(' + YEAR + r')(?:\s*\(\d+\))?\s*', re.I)
AMOUNT = re.compile(r'(?:[$£€¥]\s*)?[-+]?(?:\d+(?:,\d{3})*(?:\.\d*)?|\.\d+)(?:\s*%)?')


def normalized_label(value):
    return re.sub(r'\s+', ' ', re.sub(r'[^\w]', ' ', str(value).casefold())).strip()


def source_amount(value):
    text = str(value).strip().replace('−', '-').replace('–', '-')
    accounting = text.startswith('(') and text.endswith(')')
    if accounting:
        text = text[1:-1].strip()
        if text.startswith(('-', '+')):
            raise ValueError('Conflicting accounting sign')
    if not AMOUNT.fullmatch(text):
        raise ValueError('Source cell is not a bare financial amount')
    currency = next((symbol for symbol in '$£€¥' if symbol in text), '')
    percent = '%' in text
    number = Decimal(re.sub(r'[$£€¥%,\s]', '', text))
    if accounting:
        number = -number
    return number, currency, percent


def percentage_change(public, supplied_tables):
    question = str(public.get('question', ''))
    match = CHANGE.fullmatch(question)
    if match is None:
        return None
    requested = normalized_label(match['label'])
    if match['start']:
        start, end = match['start'], match['end']
    else:
        start, end = sorted((match['left'], match['right']))
    if start == end or set(re.findall(r'\b' + YEAR + r'\b', question)) != {start, end}:
        return None
    candidates = []
    for table_index, table in enumerate(supplied_tables):
        if not isinstance(table, list):
            continue
        for row_index, row in enumerate(table):
            if not isinstance(row, list) or not row or normalized_label(row[0]) != requested:
                continue
            for header_index, header in enumerate(table[:row_index]):
                if not isinstance(header, list) or len(header) != len(row):
                    continue
                if normalized_label(header[0]) not in ('', 'year', 'years', 'fiscal year', 'fiscal years'):
                    continue
                context = ' '.join(str(cell) for heading in table[:header_index + 1] if isinstance(heading, list) for cell in heading)
                if re.search(r'\bquarter|\b(?:three|six|nine|3|6|9)\s+months\b', context, re.I):
                    continue
                columns = {}
                for column, cell in enumerate(header[1:], start=1):
                    year = YEAR_HEADER.fullmatch(str(cell))
                    if year:
                        columns.setdefault(year[1], []).append(column)
                if len(columns.get(start, [])) != 1 or len(columns.get(end, [])) != 1:
                    continue
                start_column, end_column = columns[start][0], columns[end][0]
                try:
                    beginning, start_currency, start_percent = source_amount(row[start_column])
                    ending, end_currency, end_percent = source_amount(row[end_column])
                except (ValueError, InvalidOperation):
                    continue
                if beginning == 0 or start_percent != end_percent:
                    continue
                if start_currency and end_currency and start_currency != end_currency:
                    continue
                candidates.append({'table_index': table_index, 'row_index': row_index,
                                   'year_header_index': header_index, 'source_label': row[0],
                                   'start_year': start, 'end_year': end,
                                   'source_cells': [row[start_column], row[end_column]],
                                   'source_columns': [start_column, end_column],
                                   'beginning': beginning, 'ending': ending})
    if len(candidates) != 1:
        return None
    source = candidates[0]
    beginning, ending = source.pop('beginning'), source.pop('ending')
    with localcontext() as context:
        context.prec = 50
        result = (ending - beginning) / beginning * 100
    source.update(expression='(' + str(ending) + '-(' + str(beginning) + '))/(' + str(beginning) + ')*100',
                  result=format(result, 'f'), display_unit='percentage_points', scale_hint='percent',
                  exact_public_row_and_years_verified=True, inferred_currency_conversion=False,
                  model_calls=0)
    return source
