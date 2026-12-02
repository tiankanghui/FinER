import json
import re
from decimal import Decimal


def scope(question):
    query = str(question)
    if not re.search(r'how many quarters', query, re.I) or not re.search(r'same quarter', query, re.I):
        return None
    matched = re.search(r'in\s+(20\d{2})\s+higher\s+than.*?(20\d{2})\s+by\s+(HK\$|HKD|US\$|USD|CNY)\s*([\d.]+)\s+(billion|million|bn|mn)\s+or more', query, re.I)
    if not matched or matched[1] == matched[2]:
        return None
    threshold = Decimal(matched[4])
    if not threshold.is_finite() or threshold < 0:
        return None
    currency = {'hkd': 'HK$', 'usd': 'US$'}.get(matched[3].casefold(), matched[3].upper())
    scale = {'bn': 'billion', 'mn': 'million'}.get(matched[5].casefold(), matched[5].casefold())
    return {'current_year': matched[1], 'baseline_year': matched[2], 'threshold': str(threshold), 'unit': currency + ' ' + scale,
            'operation': 'current_minus_baseline_ge_threshold', 'comparison_universe': ['Q1', 'Q2', 'Q3', 'Q4']}


def compute(plan, policy):
    if not isinstance(plan, dict) or plan.get('unit') != policy['unit'] or not isinstance(plan.get('quarters'), list):
        raise ValueError('Return the requested currency unit and complete quarters list')
    rows = plan['quarters']
    if len(rows) != 4 or {row.get('quarter') for row in rows if isinstance(row, dict)} != set(policy['comparison_universe']):
        raise ValueError('Read all four distinct quarters; do not omit losing or near-threshold quarters')
    threshold = Decimal(policy['threshold'])
    audited = []
    for row in sorted(rows, key=lambda row: row['quarter']):
        values = []
        for field in ('current', 'baseline'):
            if type(row.get(field)) not in (int, float, str):
                raise ValueError('Each quarter needs both numeric series values')
            value = Decimal(str(row[field]))
            if not value.is_finite() or abs(value) > Decimal('1e60'):
                raise ValueError('Quarter values must be finite and bounded')
            values.append(value)
        difference = values[0] - values[1]
        audited.append({'quarter': row['quarter'], 'current': str(values[0]), 'baseline': str(values[1]),
                        'difference': str(difference), 'selected': difference >= threshold})
    return sum(row['selected'] for row in audited), audited


def solve(policy, original, sdk, planning_messages, request, native_objects):
    stage = ('INTERNAL COMPLETE QUARTER-SERIES EXTRACTION, not final answering. Read the chart and its legend. '
             'Read BOTH requested year series for EVERY Q1, Q2, Q3, Q4, including quarters that fail the comparison. '
             'Do not select quarters or compute the count yourself; a Decimal tool compares them. Return exactly JSON '
             '{"unit":"requested currency scale","quarters":[{"quarter":"Q1","current":0,"baseline":0},'
             '{"quarter":"Q2","current":0,"baseline":0},{"quarter":"Q3","current":0,"baseline":0},'
             '{"quarter":"Q4","current":0,"baseline":0}]}. Replace all placeholders with chart readings. '
             'Check which legend color represents each year; use the same unit scale for both. No final answer keys or prose.')
    messages = planning_messages(original, stage)
    messages.append({'role': 'user', 'content': 'Source-question comparison policy, not chart readings: ' + json.dumps(policy)})
    for attempt in range(2):
        response = request(sdk, messages, 'complete_quarter_series' if attempt == 0 else 'quarter_series_repair', 8192 if attempt == 0 else 4096)
        if response.get('error'):
            return None
        candidates = native_objects(response.get('content', ''))
        plan = next((value for value in reversed(candidates) if 'quarters' in value), None)
        try:
            count, audit = compute(plan, policy)
            sdk.note({'tool': 'complete_quarter_comparison_counter', 'policy': policy, 'source_readings': audit,
                      'result': count, 'source_readings_not_independently_verified': True, 'private_labels_used': False})
            return {'answer': count, 'unit': 'quarters', 'reasoning':
                    'Compared every quarter using ' + policy['current_year'] + ' minus ' + policy['baseline_year'] +
                    ' >= ' + policy['threshold'] + ' ' + policy['unit'] + ': ' +
                    '; '.join(row['quarter'] + ': ' + row['difference'] + (' selected' if row['selected'] else ' not selected') for row in audit) + '.'}
        except (ValueError, TypeError, ArithmeticError, KeyError) as exception:
            sdk.note({'tool': 'complete_quarter_comparison_counter', 'error': str(exception)})
            messages.extend([{'role': 'assistant', 'content': response.get('content', '')},
                             {'role': 'user', 'content': 'Repair the extraction protocol against the original chart. ' + str(exception)}])
    return None
