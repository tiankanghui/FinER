import ast
import re


FUNCTIONS = {'add', 'subtract', 'sub', 'multiply', 'mul', 'divide', 'div', 'exp', 'pow', 'greater',
             'table', 'table_cell', 'table_sum', 'table_average', 'table_min', 'table_max',
             'sum', 'mean', 'avg', 'min', 'max', 'abs'}


def statements(expression):
    parts = []
    start = 0
    stack = []
    quoted = None
    escaped = False
    for position, character in enumerate(expression):
        if quoted:
            if escaped:
                escaped = False
            elif character == '\\':
                escaped = True
            elif character == quoted:
                quoted = None
        elif character in ('"', "'"):
            quoted = character
        elif character in '([{':
            stack.append(character)
        elif character in ')]}':
            if not stack or '([{'.index(stack.pop()) != ')]}'.index(character):
                raise ValueError('Unbalanced financial assignment expression')
        elif character in ',;' and not stack:
            parts.append(expression[start:position].strip())
            start = position + 1
    if quoted or stack:
        raise ValueError('Incomplete financial assignment expression')
    parts.append(expression[start:].strip())
    if len(parts) > 32 or any(not part for part in parts):
        raise ValueError('Financial assignments require bounded complete steps')
    return parts


def offset(lines, line, column):
    return sum(len(part) for part in lines[:line - 1]) + len(lines[line - 1].encode('utf-8')[:column].decode('utf-8'))


def substitute(expression, bindings):
    tree = ast.parse(expression, mode='eval')
    if sum(1 for node in ast.walk(tree)) > 256:
        raise ValueError('Financial assignment AST exceeds its safety bound')
    lines = expression.splitlines(keepends=True)
    replacements = []
    used = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Name):
            continue
        if node.id in bindings:
            start = offset(lines, node.lineno, node.col_offset)
            end = offset(lines, node.end_lineno, node.end_col_offset)
            replacements.append((start, end, '(' + bindings[node.id] + ')'))
            used.add(node.id)
        elif node.id not in FUNCTIONS | {'none', 'None'} and not re.fullmatch(r'const_(?:m1|\d+)', node.id):
            raise ValueError('Unknown or forward financial assignment reference: ' + node.id)
    for start, end, replacement in sorted(replacements, reverse=True):
        expression = expression[:start] + replacement + expression[end:]
        if len(expression) > 16000:
            raise ValueError('Financial assignment expansion exceeds its safety bound')
    if sum(1 for node in ast.walk(ast.parse(expression, mode='eval'))) > 256:
        raise ValueError('Expanded financial assignment AST exceeds its safety bound')
    return expression, used


def assignment_expression(expression):
    if not isinstance(expression, str) or ':=' not in expression:
        return expression
    if len(expression) > 16000:
        raise ValueError('Financial assignment expression exceeds its safety bound')
    parts = statements(expression)
    bindings = {}
    dependencies = {}
    for part in parts[:-1]:
        match = re.fullmatch(r'([A-Za-z][A-Za-z0-9_]*)\s*:=\s*(.+)', part, re.S)
        if match is None:
            raise ValueError('Only named bounded assignments may precede the final expression')
        name, value = match.groups()
        if name in bindings or name in FUNCTIONS | {'none', 'None'} or name.startswith('const_'):
            raise ValueError('Duplicate or reserved financial assignment name')
        bindings[name], dependencies[name] = substitute(value.strip(), bindings)
    if not bindings or ':=' in parts[-1]:
        raise ValueError('Financial assignments require a final result expression')
    final, used = substitute(parts[-1], bindings)
    pending = list(used)
    while pending:
        for dependency in dependencies[pending.pop()]:
            if dependency not in used:
                used.add(dependency)
                pending.append(dependency)
    if used != set(bindings):
        raise ValueError('Financial assignments contain unused intermediates')
    return final


def qualified_tables(qualifier, public, table_list, normalize):
    if not isinstance(qualifier, str) or not normalize(qualifier):
        raise ValueError('Table qualifier must be a nonempty source label')
    raw = public.get('tables')
    if isinstance(raw, dict):
        matches = [table for name, table in raw.items() if normalize(name) == normalize(qualifier)]
        if len(matches) != 1:
            raise ValueError('Named table qualifier must uniquely match its source table')
        return matches
    source = str(public.get('text', ''))
    if ' ' + normalize(qualifier) + ' ' not in ' ' + normalize(source) + ' ':
        raise ValueError('Table qualifier is absent from the original report')
    return table_list
