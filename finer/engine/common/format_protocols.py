import copy
import json
import re
from decimal import Decimal, localcontext


NUMBER = r'[-+]?\d+(?:\.\d+)?'
BOXES = re.compile(r'answer_boxed\{\s*(' + NUMBER + r')\s*\}\s*interval_boxed\{\[\s*(' + NUMBER + r')\s*[,，]\s*(' + NUMBER + r')\s*\]\}')
FUNCTIONS = {'abs', 'sum', 'mean', 'min', 'max', 'ceil', 'floor', 'round', 'if', 'else'}


def output_contract_source(source):
    boundaries = list(re.finditer(r'(?im)^\s*#{1,6}\s*<?(?:Output Format|输出格式)>?\s*$', source))
    return source[boundaries[-1].end():] if boundaries else source


def record_key(source):
    contract = output_contract_source(source)
    return '描述编号' if '"描述编号"' in contract else 'description_id'


def trailing_record_list(content):
    if not isinstance(content, str) or len(content) > 100000:
        return None
    decoder = json.JSONDecoder()
    boundaries = list(re.finditer(r'(?m)^[ \t]*\[', content))
    for boundary in reversed(boundaries):
        section = content[boundary.start():].lstrip()
        try:
            value, consumed = decoder.raw_decode(section)
        except (ValueError, TypeError):
            continue
        if not isinstance(value, list) or section[consumed:].strip() not in ('', '```'):
            continue
        if all(isinstance(row, dict) and len(set(row) & {'description_id', '描述编号'}) == 1 and
               set(row) == (set(row) & {'description_id', '描述编号'}) | {'answer'} for row in value):
            return value
    return None


def record_value(content, source):
    value = content
    for depth in range(4):
        if isinstance(value, str):
            try:
                value = json.loads(value)
                continue
            except (ValueError, TypeError):
                markers = list(re.finditer(r'(?m)(?:^\s*|[{,]\s*)"final_answer"\s*:', value))
                if not markers:
                    value = trailing_record_list(value)
                    if value is None:
                        return None
                    continue
                if len(markers) != 1:
                    return None
                try:
                    value, consumed = json.JSONDecoder(strict=False).raw_decode(value[markers[0].end():].lstrip())
                    continue
                except (ValueError, TypeError):
                    return None
        if isinstance(value, dict) and 'final_answer' in value:
            value = value['final_answer']
            continue
        break
    key = record_key(source)
    if isinstance(value, dict) and value and all(re.fullmatch(r'\d+', identity) for identity in value):
        value = [{key: int(identity), 'answer': answer} for identity, answer in value.items()]
    if not isinstance(value, list):
        return value
    contract = output_contract_source(source)
    can_omit = bool(re.search(r'不必返回|无需返回|omit|need not (?:return|include)', contract, re.I))
    records = []
    for row in value:
        if not isinstance(row, dict):
            return value
        aliases = set(row) & {'description_id', '描述编号'}
        if len(aliases) != 1 or set(row) != aliases | {'answer'}:
            return value
        identity = row[next(iter(aliases))]
        if isinstance(identity, str) and re.fullmatch(r'\d+', identity):
            identity = int(identity)
        if row['answer'] is None and can_omit:
            continue
        answer = [row['answer']] if type(row['answer']) is int and row['answer'] > 0 else row['answer']
        records.append({key: identity, 'answer': answer})
    return records


def calculation_plan(content, source=None):
    if not isinstance(content, str) or len(content) > 100000:
        return None
    boundaries = list(re.finditer(r'(?im)^\s*#{1,6}\s*(?:INTERNAL PLAN|CALCULATION PLAN)\s*$', content))
    if not boundaries:
        return None
    section = content[boundaries[-1].end():]
    availability = list(re.finditer(r'(?im)^\s*available\s*:\s*(true|false)\s*$', section))
    calculations = list(re.finditer(r'(?im)^\s*calculation\s*:\s*', section))
    display = re.search(r'(?im)^\s*display_unit\s*:\s*(decimal|percent)\s*$', section)
    if len(availability) != 1 or availability[0][1].casefold() != 'true' or len(calculations) != 1 or display is None:
        return None
    try:
        calculation, consumed = json.JSONDecoder().raw_decode(section[calculations[0].end():].lstrip())
    except (ValueError, TypeError):
        return None
    if not isinstance(calculation, dict) or not isinstance(calculation.get('expression'), str) or not isinstance(calculation.get('inputs'), list):
        return None
    repairs = []
    if isinstance(source, str) and len(source) <= 1000000:
        inputs = []
        for item in calculation['inputs']:
            item = dict(item) if isinstance(item, dict) else item
            quote = item.get('quote') if isinstance(item, dict) else None
            if isinstance(quote, str) and quote not in source and re.fullmatch(r'[-+]?\d+(?:\.\d+)?', quote):
                literals = []
                for match in re.finditer(r'(?<![\w.,])[-+]?\d+(?:,\d{3})*(?:\.\d+)?(?![\w,%]|\.\d)', source):
                    before = source[max(0, match.start() - 8):match.start()].rstrip(' $£€¥')
                    after = source[match.end():match.end() + 8].lstrip()
                    if before.endswith('(') or after.startswith(')'):
                        continue
                    if Decimal(match[0].replace(',', '')) == Decimal(quote):
                        literals.append(match)
                if len(literals) == 1:
                    literal = literals[0]
                    item['quote'] = literal[0]
                    repairs.append({'before': quote, 'after': literal[0], 'source_range': [literal.start(), literal.end()]})
            inputs.append(item)
        calculation = dict(calculation, inputs=inputs)
    return {'available': True, 'missing_inputs': [], 'display_unit': display[1].casefold(),
            'calculation': calculation, 'source_literal_quote_repairs': repairs}


def calculation_messages(original, stage):
    messages = copy.deepcopy(original)
    conventions = []
    for message in messages:
        content = message.get('content')
        if not isinstance(content, str) or message.get('role') not in ('user', 'system'):
            continue
        boundaries = list(re.finditer(r'(?im)^\s*#{1,6}\s*<?(?:Output Format|输出格式)>?\s*$', content))
        if boundaries:
            boundary = boundaries[-1]
            tail = content[boundary.end():]
            convention = re.search(r'\{\s*"answer"\s*:\s*(.*?)\}\s*$', tail, re.S)
            if convention:
                conventions.append(convention[1].strip())
            message['content'] = content[:boundary.start()].rstrip()
        if message.get('role') == 'system':
            message['content'] += '\n\nCURRENT INTERNAL CALCULATION STAGE.\n' + stage
    if not any(message.get('role') == 'system' for message in messages):
        messages.insert(0, {'role': 'system', 'content': stage})
    if conventions:
        messages.append({'role': 'user', 'content':
            'Numeric display and missing-data conventions (not a final JSON template):\n' + '\n'.join(conventions) +
            '\nReturn the INTERNAL source-bound calculation plan, never the final answer JSON.'})
    return messages


def normalize_calculation(calculation):
    if not isinstance(calculation, dict):
        raise ValueError('A source-bound calculation object is required')
    result = copy.deepcopy(calculation)
    inputs, expression = result.get('inputs', []), result.get('expression')
    if not isinstance(inputs, list) or len(inputs) > 64 or not isinstance(expression, str):
        raise ValueError('Invalid source-bound inputs/expression')
    names = [item.get('symbol') if isinstance(item, dict) else None for item in inputs]
    if any(not isinstance(name, str) or not name.strip() or len(name) > 120 for name in names):
        raise ValueError('Input symbols must be nonempty bounded labels')
    if len(set(names)) != len(names):
        raise ValueError('Duplicate input symbol')
    if any(name in FUNCTIONS for name in names):
        raise ValueError('An input cannot shadow an arithmetic function or keyword')
    aliases = {}
    used = set(names) | set(re.findall(r'\b[A-Za-z_][A-Za-z_0-9]*\b', expression))
    for position, name in enumerate(names):
        if re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]{0,63}', name):
            continue
        if not re.search(r'[^\W\d_]', name):
            raise ValueError('A numeric-only symbol is ambiguous with an arithmetic literal')
        pieces = re.split(r'[-+*/]', name)
        if len(pieces) > 1 and all(piece.strip() in names for piece in pieces):
            raise ValueError('An input label is ambiguous with an expression over other bindings')
        alias = 'source_' + str(position)
        while alias in used:
            alias += '_'
        used.add(alias)
        aliases[name] = alias
        inputs[position]['symbol'] = alias
    if aliases:
        pattern = r'(?<!\w)(?:' + '|'.join(re.escape(name) for name in sorted(aliases, key=len, reverse=True)) + r')(?!\w)'
        result['expression'] = re.sub(pattern, lambda match: aliases[match[0]], expression)
    return result, aliases


def interval_rule(source):
    normalized = source.replace('−', '-').replace('–', '-').replace('％', '%')
    exact = re.search(r'\(\s*1\s*-\s*([\d.]+)\s*%\s*\)\s*[,，][^\n]{0,100}?\(\s*1\s*\+\s*([\d.]+)\s*%\s*\)', normalized)
    if exact:
        lower, upper = Decimal(exact[1]) / 100, Decimal(exact[2]) / 100
        if 0 <= lower <= 1 and 0 <= upper <= 1:
            return 'exact', lower, upper
    bounded = re.search(r'(?:score|得分|答案|prediction)[^\n]{0,30}?\(\s*1\s*±\s*([\d.]+)\s*%\s*\)', normalized, re.I)
    if bounded:
        width = Decimal(bounded[1]) / 100
        if 0 <= width <= 1:
            return 'bounded', width, width
    return None


def decimal_text(value):
    return format(value, 'f')


def render_boxes(content, source):
    if not isinstance(content, str):
        return content
    matches = list(BOXES.finditer(content))
    if not matches:
        return content
    central_text, lower_text, upper_text = matches[-1].groups()
    central, lower, upper = [Decimal(token) for token in (central_text, lower_text, upper_text)]
    rule = interval_rule(source)
    if rule and central >= 0:
        with localcontext() as context:
            context.prec = max(60, len(central_text) + 20)
            floor, ceiling = central * (1 - rule[1]), central * (1 + rule[2])
            if rule[0] == 'exact' or not floor <= lower <= central <= upper <= ceiling:
                lower_text, upper_text = decimal_text(floor), decimal_text(ceiling)
    if re.search(r'two decimal|两位小数|带有两位小数', source, re.I) and central == central.quantize(Decimal('.01')):
        central_text = format(central, '.2f')
        if not rule:
            lower_text, upper_text = [format(Decimal(token), '.2f') for token in (lower_text, upper_text)]
    return 'answer_boxed{' + central_text + '}\ninterval_boxed{[' + lower_text + ',' + upper_text + ']}'


def box_errors(value, source):
    if not isinstance(value, str) or not BOXES.fullmatch(value.strip()):
        return ['Return exactly the two required boxed value/interval lines']
    central, lower, upper = [Decimal(token) for token in BOXES.fullmatch(value.strip()).groups()]
    errors = []
    if not lower <= central <= upper:
        errors.append('The interval must contain the central prediction')
    if re.search(r'(?:score range is\s*0\s*to\s*100|得分范围为\s*0\s*到\s*100)', source, re.I) and not 0 <= central <= 100:
        errors.append('The sentiment score must remain in the stated 0-to-100 range')
    if central < 0 and re.search(r'closing price|收盘价|情绪得分|sentiment score', source, re.I):
        errors.append('The requested price or sentiment score cannot be negative')
    rule = interval_rule(source)
    if rule:
        with localcontext() as context:
            context.prec = max(60, len(value) + 20)
            floor, ceiling = central * (1 - rule[1]), central * (1 + rule[2])
            if rule[0] == 'exact' and (lower != floor or upper != ceiling):
                errors.append('Interval endpoints must implement the explicitly stated multipliers exactly')
            elif rule[0] == 'bounded' and not floor <= lower <= central <= upper <= ceiling:
                errors.append('The interval exceeds the explicitly stated relative bounds')
    return errors
