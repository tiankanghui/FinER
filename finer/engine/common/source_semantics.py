import json
import re
from decimal import Decimal


def normalized(value):
    return ' '.join(re.findall(r'[a-z0-9]+', str(value).casefold()))


def number_text(value):
    text = format(value, 'f')
    return text.rstrip('0').rstrip('.') if '.' in text else text


def question_years(question):
    return set(re.findall(r'\b(?:19|20)\d{2}\b', question))


def selected_column(header, question):
    years = question_years(question)
    if len(years) != 1:
        return None
    year = next(iter(years))
    candidates = [column for column, label in enumerate(header[1:], 1)
                  if set(re.findall(r'(?:19|20)\d{2}', str(label))) == {year}]
    if 'actual' in question.casefold():
        candidates = [column for column in candidates if 'actual' in str(header[column]).casefold()]
    return candidates[0] if len(candidates) == 1 else None


def row_matches(table, question):
    query = ' ' + normalized(question) + ' '
    matches = [(position, row) for position, row in enumerate(table[1:], 1)
               if row and len(normalized(row[0])) >= 4 and ' ' + normalized(row[0]) + ' ' in query and
               not re.fullmatch(r'(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2}', normalized(row[0]))]
    if not matches:
        return []
    longest = max(len(normalized(row[0])) for position, row in matches)
    return [(position, row) for position, row in matches if len(normalized(row[0])) == longest]


def binding(table_id, row_id, column, table):
    return {'table': table_id, 'row': row_id, 'column': column,
            'row_label': str(table[row_id][0]), 'column_label': str(table[0][column]),
            'cell_quote': str(table[row_id][column])}


def aggregate_scope(table, question):
    header_years = [set(re.findall(r'(?:19|20)\d{2}', str(label))) for label in table[0][1:]]
    if any(len(years) != 1 for years in header_years) or len(set().union(*header_years)) != len(header_years):
        return False
    requested = question_years(question)
    if requested and (any(len(years) != 1 for years in header_years) or requested != set().union(*header_years)):
        return False
    counts = {'two': 2, 'three': 3, 'four': 4, 'five': 5}
    count = re.search(r'\b(two|three|four|five|\d+)[ -]+years?\b', question, re.I)
    if count and counts.get(count[1].casefold(), int(count[1]) if count[1].isdigit() else 0) != len(table[0]) - 1:
        return False
    return True


def structured_plan(public, table_list, parse_number):
    question = str(public.get('question', ''))
    query = question.casefold()
    if boolean_question(question):
        return None
    if re.search(r'\b(?:change|growth|increase|decrease|difference|weighted|excluding|adjusted|counterfactual)\b', query):
        return None
    candidates = []
    for table_id, table in enumerate(table_list):
        if len(table) < 2 or len(table[0]) < 2:
            continue
        column = selected_column(table[0], question)
        matches = row_matches(table, question)
        residual = ' ' + normalized(question) + ' '
        if len(matches) == 1:
            residual = residual.replace(' ' + normalized(matches[0][1][0]) + ' ', ' ')
        if re.search(r'\b(?:percent(?:age)?|portion|proportion|ratio|fraction|divid\w*|times|product|multiply|multiplied|'
                     r'difference|change|growth|increase|decrease|exceed\w*|count|compared|relative|more|less|than|'
                     r'return|yield)\b|\bhow many\b', residual):
            if not re.search(r'\boperating (?:profit )?margin\b|\bdebt (?:to )?equity\b', residual):
                continue
        aggregate = next((operation for pattern, operation in
                          ((r'\baverage\b|\bmean\b', 'table_average'), (r'\bgreatest\b|\bhighest\b|\bmaximum\b|\bmax\b', 'table_max'),
                           (r'\bleast\b|\blowest\b|\bminimum\b|\bsmallest\b', 'table_min'),
                           (r'\btotal\b|\bsum\b|\bcombined\b', 'table_sum'))
                          if re.search(pattern, residual)), None)
        if column is not None and aggregate == 'table_sum' and not re.search(r'\bsum\b|\bcombined\b', residual):
            aggregate = None
        if aggregate and aggregate_scope(table, question) and len(matches) == 1:
            row_id, row = matches[0]
            if len(row) != len(table[0]) or any(character in str(row[0]) for character in ',()'):
                continue
            try:
                amounts = [parse_number(cell) for cell in row[1:]]
            except (ValueError, ArithmeticError):
                continue
            if len(amounts) == len(row) - 1:
                candidates.append({'program': aggregate + '(' + str(row[0]) + ', none)',
                    'operation': aggregate, 'source_bindings': [binding(table_id, row_id, position, table) for position in range(1, len(row))]})
        elif column is not None and not aggregate:
            roles = None
            if re.search(r'\boperating (?:profit )?margin\b', query):
                roles = ({'operating income', 'operating profit'}, {'sales', 'net sales', 'revenue', 'revenues', 'net revenue'})
            elif re.search(r'\bdebt (?:to|equity)|\bdebt.*?equity\b', normalized(question)):
                roles = ({'debt securities', 'total debt', 'debt'}, {'equity securities', 'total equity', 'equity', 'stockholders equity', 'shareholders equity'})
            if roles:
                selected = [[(position, row) for position, row in enumerate(table[1:], 1) if row and normalized(row[0]) in names] for names in roles]
                if any(len(rows) != 1 for rows in selected):
                    continue
                numerator_id, numerator = selected[0][0]
                denominator_id, denominator = selected[1][0]
                if len(numerator) != len(table[0]) or len(denominator) != len(table[0]):
                    continue
                try:
                    allocation = 'allocation' in normalized(' '.join(str(cell) for cell in table[0]))
                    values = [parse_number(str(row[column]).replace('%', '') if allocation else row[column]) for row in (numerator, denominator)]
                    if not values[1]:
                        continue
                    candidates.append({'program': 'divide(' + ', '.join(number_text(value) for value in values) + ')',
                        'operation': 'source_column_ratio', 'source_bindings': [binding(table_id, position, column, table) for position in (numerator_id, denominator_id)]})
                except (ValueError, ArithmeticError):
                    continue
            elif len(matches) == 1 and not re.search(r'\b(?:ratio|proportion|return|compared|more|less|percentage|fraction|portion|times|relative)\b', query):
                row_id, row = matches[0]
                if len(row) != len(table[0]):
                    continue
                try:
                    value = parse_number(row[column])
                    candidates.append({'program': 'add(' + number_text(value) + ', 0)', 'operation': 'source_column_level',
                                       'source_bindings': [binding(table_id, row_id, column, table)]})
                except (ValueError, ArithmeticError):
                    continue
    return candidates[0] if len(candidates) == 1 else None


def cash_coverage_plan(public):
    question = str(public.get('question', ''))
    source = public.get('text', '')
    if not isinstance(source, str) or not re.search(r'financing activities', question, re.I) or not re.search(r'sufficient.*?cover.*?capital expenditures', question, re.I):
        return None
    base = re.search(r'year ended[^?]{0,65}?\b((?:19|20)\d{2})\b', question, re.I)
    target = re.search(r'capital expenditures for fiscal\s*((?:19|20)\d{2})', question, re.I)
    if not base or not target:
        return None
    cash_pattern = r'financing activities during the year ended[^"\n]{0,65}?\b' + base[1] + r'\b[^"\n]{0,35}?provided cash of\s*\$\s*([\d.]+)\s+(million|billion)'
    expense_pattern = r'capital expenditures for fiscal\s*' + target[1] + r'\s+are estimated to be approximately\s*\$\s*([\d.]+)\s+to\s*\$\s*([\d.]+)\s+(million|billion)'
    cash_matches, expense_matches = list(re.finditer(cash_pattern, source, re.I)), list(re.finditer(expense_pattern, source, re.I))
    cash_values = {Decimal(match[1]) * (1000 if match[2].casefold() == 'billion' else 1) for match in cash_matches}
    ranges = {(Decimal(match[1]) * (1000 if match[3].casefold() == 'billion' else 1),
               Decimal(match[2]) * (1000 if match[3].casefold() == 'billion' else 1)) for match in expense_matches}
    if len(cash_values) != 1 or len(ranges) != 1:
        return None
    cash = next(iter(cash_values))
    lower, upper = next(iter(ranges))
    if cash < lower:
        threshold = lower
    elif cash > upper:
        threshold = upper
    else:
        return None
    return {'program': 'greater(' + number_text(cash) + ', ' + number_text(threshold) + ')',
            'operation': 'source_cash_coverage', 'source_bindings': [{'quote': match[0], 'source_range': [match.start(), match.end()]} for match in (cash_matches[0], expense_matches[0])]}


def boolean_question(question):
    query = str(question).strip().casefold()
    return bool(re.match(r'^(?:did|does|do|is|are|was|were|can|could|will|would|has|have)\b', query) or
                not re.match(r'^(?:what|which|how|when|where)\b', query) and
                re.search(r'\b(?:did|does|is|are|was|were|can|could|will|would|has|have)\b.*?\b(?:sufficient|enough|cover|greater|higher|lower|less|exceed)\b', query))


def narrative_values(public, table_list, parse_number, scoped):
    text = public.get('text', '')
    if not isinstance(text, str):
        return set()
    try:
        document = json.loads(text)
    except (ValueError, TypeError):
        document = None
    if isinstance(document, dict):
        text = '\n'.join(str(item) for key in ('pre_text', 'post_text') for item in document.get(key, [])
                         if isinstance(document.get(key), list))
    years = question_years(str(public.get('question', '')))
    factors = {'thousand': Decimal(1000), 'million': Decimal(1000000), 'billion': Decimal(1000000000)}
    unit_names = {match[1].casefold() for table in table_list if table and table[0]
                  for match in re.finditer(r'\bin\s+(thousand|million|billion)s?\b', str(table[0][0]), re.I)}
    target = factors[next(iter(unit_names))] if len(unit_names) == 1 else None
    values = set()
    for segment in re.split(r'\n|(?<=[.!?])\s+(?=[A-Z])', text):
        if scoped and (not years or not question_years(segment) or not question_years(segment) <= years):
            continue
        for token in re.findall(r'\(?[-+]?\d[\d,]*(?:\.\d+)?%?\)?', segment):
            try:
                values.add(parse_number(token))
            except (ValueError, ArithmeticError):
                pass
        for match in re.finditer(r'(?<![\w.])([-+]?\d[\d,]*(?:\.\d+)?)\s+(thousand|million|billion)s?\b', segment, re.I):
            amount = parse_number(match[1]) * factors[match[2].casefold()]
            values.add(amount)
            if target is not None:
                values.add(amount / target)
    return values


def source_values(public, table_list, parse_number):
    question = str(public.get('question', ''))
    scoped = []
    for table in table_list:
        if not table:
            continue
        column = selected_column(table[0], question)
        if column is not None:
            scoped.extend(row[column] for row in table[1:] if len(row) == len(table[0]))
    cells = scoped or [cell for table in table_list for row in table[1:] for cell in row[1:]]
    values = set()
    for cell in cells:
        try:
            values.add(parse_number(cell))
            if '%' in str(cell):
                values.add(parse_number(str(cell).replace('%', '')))
        except (ValueError, ArithmeticError):
            pass
    values.update(narrative_values(public, table_list, parse_number, bool(scoped)))
    return values, bool(scoped)


def revision_errors(initial, revised, public, table_list, parse_number, parse_steps):
    values, scoped = source_values(public, table_list, parse_number)
    if not values:
        return []
    constants = {Decimal(value) for value in (0, 1, 2, 3, 4, 12, 100, 360, 365, 1000, 10000, 1000000, 1000000000)}
    errors = []
    for operation, left, right in parse_steps(revised['program']):
        if operation.startswith('table_'):
            if scoped and not re.search(r'\baverage|\bmean|\btotal|\bsum|\bhighest|\blowest|\bmaximum|\bminimum', str(public.get('question', '')), re.I):
                errors.append('A named-year question cannot be changed into an all-period table aggregate')
            continue
        for operand in (left, right):
            if operand is None or operand.startswith('#'):
                continue
            value = parse_number(operand.removeprefix('const_')) if operand != 'const_m1' else Decimal(-1)
            if value not in values and abs(value) not in constants:
                errors.append('Revision operand is not bound to supplied' + (' requested-year cells: ' if scoped else ' source: ') + operand)
    if boolean_question(public.get('question', '')) and revised.get('answer') not in ('yes', 'no'):
        errors.append('The current comparison question requires a yes/no result, not a numeric difference')
    if 'fractions, not multiplied by 100' in str(public.get('instruction', '')) and re.search(r'\brate\b', str(public.get('question', '')), re.I):
        try:
            before, after = Decimal(initial['answer']), Decimal(revised['answer'])
            if before and after == before * 100:
                errors.append('Revision changed a fractional rate into percentage points against the original contract')
        except (ValueError, ArithmeticError):
            pass
    return errors


def recover_plan(content):
    if not isinstance(content, str) or len(content) > 100000:
        return None
    offset = content.find('{')
    if offset < 0:
        return None
    decoder = json.JSONDecoder()
    depth, list_depth, previous, fields = 0, 0, '', {}
    allowed = {'expression': str, 'program': str, 'unit': str, 'table_query': dict, 'count_items': list}
    while offset < len(content):
        character = content[offset]
        if character == '"':
            try:
                token, consumed = decoder.raw_decode(content[offset:])
            except (ValueError, TypeError):
                break
            following = offset + consumed
            while following < len(content) and content[following].isspace():
                following += 1
            if depth == 1 and list_depth == 0 and previous in ('{', ',') and token in allowed and following < len(content) and content[following] == ':':
                if token in fields:
                    return None
                start = following + 1
                try:
                    value_source = content[start:].lstrip()
                    value, consumed_value = decoder.raw_decode(value_source)
                except (ValueError, TypeError):
                    value = None
                if isinstance(value, allowed[token]):
                    suffix = value_source[consumed_value:].lstrip()
                    if suffix and suffix[0] not in ',}':
                        return None
                    fields[token] = value
            offset += consumed
            previous = '"'
            continue
        if character == '{':
            depth += 1
        elif character == '}':
            depth -= 1
            if depth < 0:
                return None
            if depth == 0:
                break
        elif character == '[':
            list_depth += 1
        elif character == ']':
            list_depth -= 1
            if list_depth < 0:
                return None
        if not character.isspace():
            previous = character
        offset += 1
    return fields if fields.get('expression') or fields.get('program') or fields.get('table_query') or fields.get('count_items') else None
