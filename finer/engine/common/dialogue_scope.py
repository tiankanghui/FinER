import json
import re
from decimal import Decimal, localcontext


def questions(messages):
    result = []
    for message in messages:
        content = message.get('content')
        if message.get('role') != 'user' or not isinstance(content, str):
            continue
        matches = list(re.finditer(r'(?im)^\s*Question\s*:\s*', content))
        if matches:
            result.append(content[matches[-1].end():].strip())
    return result


def operation(question):
    if re.search(r'\ball\s+(?:the\s+)?(?:years|periods)\b|\b(?:entire|whole)\s+(?:period|range)\b', question, re.I):
        return 'other'
    if re.search(r'\b(?:percentage|percent)\s+change\b|\bwhat\s+percentage\s+does\s+this\s+represent\b|\b(?:change|variation)\b.*\b(?:percentage|percent)\b|\bthis\s+change\s+represent\s+in\s+relation\s+to\b', question, re.I):
        return 'percentage_change'
    if re.search(r'\bnet\s+change\b|\bvariation\b|\bchange\b.*\b(?:from|subsequent\s+year)\b|\bsubsequent\s+year\b.*\bchange\b', question, re.I):
        return 'net_change'
    if re.search(r'\b(?:average|mean|median|ratio|portion|proportion|difference|change|growth|increase|decrease|total number|including|greater|higher|less|lower|percent)\b', question, re.I):
        return 'other'
    return 'level'


def metric(question, table_list, row_matches, normalize):
    matched = {str(row[0]) for table in table_list for position, row in row_matches(table, question)
               if re.search(r'[a-z]', normalize(row[0])) and not re.fullmatch(
                   r'(?:year\s+)?\d{4}|(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d[\d\s]*', normalize(row[0]))}
    if len(matched) == 1:
        return next(iter(matched))
    if matched:
        return None
    match = re.search(r'\bwhat\s+(?:is|was|were)\s+(?:the\s+)?(.+?)\s+in\s+(?:the\s+year\s+)?(?:19|20)\d{2}\b', question, re.I)
    if match and not re.search(r'\b(?:that|this|it|they|those|these|about)\b', match[1], re.I):
        return match[1].strip()
    return None


def resolve(messages, public, table_list, row_matches, normalize):
    history = questions(messages)
    current = str(public.get('question', '')).strip()
    if len(history) < 2 or normalize(history[-1]) != normalize(current):
        return None
    state = {'metric': None, 'anchor_year': None, 'level_years': [], 'comparison_years': None,
             'previous_operation': None}
    resolved = None
    for position, question in enumerate(history):
        current_operation = operation(question)
        candidate = metric(question, table_list, row_matches, normalize) if current_operation in ('level', 'net_change', 'percentage_change') else None
        prior_comparison = state['comparison_years']
        subsequent = bool(re.search(r'\bsubsequent\s+year\s+of\s+(?:this|that|the)\s+period\b', question, re.I))
        if candidate is not None:
            if state['metric'] is not None and normalize(candidate) != normalize(state['metric']):
                state['level_years'] = []
                state['comparison_years'] = None
            state['metric'] = candidate
        years = [int(value) for value in re.findall(r'\b(?:19|20)\d{2}\b', question)]
        unique = list(dict.fromkeys(years))
        year = unique[0] if len(unique) == 1 else None
        relative = bool(re.search(r'\b(?:the\s+)?(?:year\s+before|previous\s+year|prior\s+year)\b', question, re.I))
        if not unique and relative and state['anchor_year'] is not None:
            year = state['anchor_year'] - 1
        elif not unique and current_operation == 'level':
            year = state['anchor_year']
        if len(unique) == 1 and (current_operation == 'level' or re.search(r'\bas\s+of\b', question, re.I)):
            state['anchor_year'] = year
        elif relative and year is not None:
            state['anchor_year'] = year
        if current_operation == 'level' and year is not None:
            state['anchor_year'] = year
            if state['metric'] is not None and (not state['level_years'] or state['level_years'][-1] != year):
                state['level_years'].append(year)
                state['level_years'] = state['level_years'][-2:]
        if current_operation == 'net_change':
            if len(unique) == 2:
                directed = re.search(r'\bfrom\s+(\d{4})\s+to\s+(\d{4})\b', question, re.I)
                state['comparison_years'] = [int(directed[1]), int(directed[2])] if directed else sorted(unique)
            elif not unique and subsequent and prior_comparison is not None:
                state['comparison_years'] = [prior_comparison[-1], prior_comparison[-1] + 1]
            elif not unique and len(state['level_years']) == 2 and state['previous_operation'] == 'level':
                state['comparison_years'] = sorted(state['level_years'])
            else:
                state['comparison_years'] = None
            if state['comparison_years'] is not None:
                state['anchor_year'] = state['comparison_years'][-1]
        compatible_base = current_operation == 'percentage_change' and len(unique) == 1 and state['comparison_years'] is not None and unique[0] == state['comparison_years'][0]
        if position == len(history) - 1 and (not unique or compatible_base) and state['metric'] is not None:
            ellipsis = re.search(r'\bwhat\s+about\b|\bwhat\s+(?:was|is)\s+(?:that|this|it)\b|\bhow\s+much\s+(?:was|is)\s+(?:that|this|it)\b', question, re.I)
            if current_operation == 'level' and year is not None and (relative or ellipsis):
                resolved = {'question': 'What was ' + state['metric'] + ' in ' + str(year) + '?',
                            'operation': 'level', 'years': [year], 'metric': state['metric']}
            elif current_operation in ('net_change', 'percentage_change') and state['comparison_years'] is not None and (
                    current_operation == 'net_change' and (subsequent or re.search(r'\bnet\s+change\s*\??\s*$', question, re.I)) or
                    current_operation == 'percentage_change' and state['previous_operation'] == 'net_change'):
                before, after = state['comparison_years']
                label = 'net change' if current_operation == 'net_change' else 'percentage change'
                resolved = {'question': 'What was the ' + label + ' in ' + state['metric'] +
                            ' from ' + str(before) + ' to ' + str(after) + '?',
                            'operation': current_operation, 'years': [before, after], 'metric': state['metric']}
        if current_operation not in ('net_change', 'percentage_change', 'level'):
            state['comparison_years'] = None
            state['level_years'] = []
            state['metric'] = None
        state['previous_operation'] = current_operation
    if resolved is not None:
        resolved.update(original_question=current, history_questions=history,
                        source='Prior user questions only; no future turns or previous numeric answers')
    return resolved


def comparison_plan(public, resolution, table_list, parse_number, number_text, normalize, selected_column):
    if resolution['operation'] not in ('net_change', 'percentage_change') or len(resolution['years']) != 2:
        return None
    before, after = resolution['years']
    matches = []
    for table in table_list:
        if not table:
            continue
        first, last = selected_column(table[0], str(before)), selected_column(table[0], str(after))
        if first is None or last is None:
            continue
        for row in table[1:]:
            if len(row) != len(table[0]) or normalize(row[0]) != normalize(resolution['metric']):
                continue
            try:
                earlier, later = parse_number(row[first]), parse_number(row[last])
            except (ValueError, ArithmeticError):
                continue
            program = 'subtract(' + number_text(later) + ', ' + number_text(earlier) + ')'
            if resolution['operation'] == 'percentage_change':
                if not earlier:
                    continue
                program += ', divide(#0, ' + number_text(earlier) + ')'
            matches.append({'program': program, 'row_label': str(row[0]),
                            'earlier_source': [str(table[0][first]), str(row[first])],
                            'later_source': [str(table[0][last]), str(row[last])],
                            'unit': 'source fraction' if resolution['operation'] == 'percentage_change' else 'source display unit'})
    return matches[0] if len(matches) == 1 else None


def arithmetic_followup(messages, public, table_list, parse_number, number_text, normalize, selected_column):
    history = questions(messages)
    current = str(public.get('question', '')).strip()
    if len(history) < 2 or normalize(history[-1]) != normalize(current):
        return None
    match = re.fullmatch(r'(?:and\s+)?what\s+is\s+that\s+divided\s+by\s+(.+?)\??', current, re.I)
    if match is None:
        return None
    number = r'[-+]?\d+(?:\.\d+)?'
    previous = re.fullmatch(r'what\s+is\s+(' + number + r')\s+(times|multiplied\s+by|plus|minus|divided\s+by)\s+(' + number + r')\s*\??', history[-2], re.I)
    if previous is None:
        return None
    years = set(re.findall(r'\b(?:19|20)\d{2}\b', match[1]))
    if len(years) != 1:
        return None
    target = re.sub(r'\b(?:in|for|the\s+year)?\s*(?:19|20)\d{2}\b', '', match[1], flags=re.I).strip(' ?')
    operation = {'times': 'multiply', 'multiplied by': 'multiply', 'plus': 'add', 'minus': 'subtract', 'divided by': 'divide'}[' '.join(previous[2].lower().split())]
    with localcontext() as context:
        context.prec = 40
        left, right = Decimal(previous[1]), Decimal(previous[3])
        if operation == 'divide' and not right or max(abs(left), abs(right)) > Decimal('1e60'):
            return None
        result = {'multiply': lambda: left * right, 'add': lambda: left + right,
                  'subtract': lambda: left - right, 'divide': lambda: left / right}[operation]()
        if not result.is_finite() or abs(result) > Decimal('1e60'):
            return None
    prefix = operation + '(' + previous[1] + ', ' + previous[3] + ')'
    matches = []
    for table in table_list:
        if not table:
            continue
        column = selected_column(table[0], next(iter(years)))
        if column is None:
            continue
        for row in table[1:]:
            if len(row) != len(table[0]) or normalize(row[0]) != normalize(target):
                continue
            try:
                denominator = parse_number(row[column])
            except (ValueError, ArithmeticError):
                continue
            if not denominator:
                continue
            matches.append({'program': prefix + ', divide(#0, ' + number_text(denominator) + ')',
                            'previous_user_arithmetic_question': history[-2], 'current_question': current,
                            'denominator_source': [str(row[0]), str(table[0][column]), str(row[column])],
                            'source': 'Recompute previous user arithmetic, never copy its assistant answer'})
    return matches[0] if len(matches) == 1 else None


def balance_plan(public, resolution, table_list, parse_number, number_text, normalize):
    if not re.search(r'\bbalance\b', resolution['metric'], re.I):
        return None
    if re.search(r'\b(?:average|adjusted|net|combined|aggregate)\b', resolution['metric'], re.I):
        return None
    try:
        context = json.loads(public.get('text', ''))
        source = '\n'.join(str(value) for field in ('pre_text', 'post_text') for value in context.get(field, []))
    except (ValueError, TypeError, AttributeError):
        source = str(public.get('text', ''))
    words = {word.rstrip('s') for word in normalize(resolution['metric']).split()} - {'balance', 'of', 'the', 'for', 'a', 'an'}
    available = {word.rstrip('s') for word in normalize(source).split()}
    if not words or not words <= available:
        return None
    matches = []
    for table in table_list:
        values = {}
        quotes = {}
        valid = True
        for row in table:
            if len(row) != 2 or not re.search(r'\bbalance\s+(?:as\s+of|at)\b', str(row[0]), re.I):
                continue
            years = re.findall(r'(?:19|20)\d{2}', str(row[0]))
            if len(years) != 1:
                valid = False
                break
            year = int(years[0])
            if year not in resolution['years']:
                continue
            if re.search(r'\bjanuary\s+1\s+(?:19|20)\d{2}\b', str(row[0]), re.I):
                continue
            if year in values:
                valid = False
                break
            try:
                values[year] = parse_number(row[1])
            except (ValueError, ArithmeticError):
                valid = False
                break
            quotes[year] = [str(row[0]), str(row[1])]
        if valid and set(values) == set(resolution['years']):
            if resolution['operation'] == 'level':
                program = 'add(' + number_text(values[resolution['years'][0]]) + ', 0)'
            else:
                before, after = resolution['years']
                program = 'subtract(' + number_text(values[after]) + ', ' + number_text(values[before]) + ')'
                if resolution['operation'] == 'percentage_change':
                    if not values[before]:
                        continue
                    program += ', divide(#0, ' + number_text(values[before]) + ')'
            matches.append({'program': program, 'source_rows': quotes, 'unit': 'source display unit'})
    return matches[0] if len(matches) == 1 else None
