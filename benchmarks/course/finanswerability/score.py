"""Score v3.1 submissions with explicit pending human-review criteria."""
from pathlib import Path
import argparse
import json
import math
from collections import Counter, defaultdict

STATUSES = ['ANSWERABLE', 'MISSING', 'AMBIGUOUS', 'FALSE_PREMISE']

def read_records(path):
    records = [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]
    ids = [row['id'] for row in records]
    if len(ids) != len(set(ids)):
        raise ValueError(f'Duplicate IDs in {path}')
    return {row['id']: row for row in records}

def valid_schema(response):
    fields = {'status', 'outputs', 'missing_inputs', 'clarification', 'correction', 'evidence'}
    if not isinstance(response, dict) or set(response) != fields:
        return False
    if response['status'] not in STATUSES:
        return False
    if not all(isinstance(response[x], str) for x in ['clarification', 'correction']):
        return False
    if not isinstance(response['missing_inputs'], list) or not all(isinstance(x, str) for x in response['missing_inputs']):
        return False
    if not isinstance(response['outputs'], list) or not isinstance(response['evidence'], list):
        return False
    names = []
    for value in response['outputs']:
        if not isinstance(value, dict) or set(value) != {'name', 'value', 'unit'}:
            return False
        if not isinstance(value['name'], str) or not isinstance(value['unit'], str):
            return False
        if type(value['value']) not in (int, float) or not math.isfinite(value['value']):
            return False
        names.append(value['name'])
    if len(names) != len(set(names)):
        return False
    return all(isinstance(x, dict) and set(x) == {'quote', 'reasoning'} and all(isinstance(v, str) for v in x.values()) for x in response['evidence'])

def convert(value, unit, canonical):
    if unit == canonical:
        return value
    if canonical == 'ratio' and unit == 'percent':
        return value / 100
    if canonical.startswith('million_') and unit == canonical[len('million_'):]:
        return value / 1_000_000
    if unit.startswith('million_') and unit[len('million_'):] == canonical:
        return value * 1_000_000
    return None

def numeric_checks(response, gold):
    by_name = {x['name']: x for x in response['outputs']}
    checks = []
    for expected in gold['required_outputs']:
        supplied = by_name.get(expected['name'])
        value = convert(supplied['value'], supplied['unit'], expected['unit']) if supplied else None
        passed = value is not None and abs(value - expected['value']) <= expected['absolute_tolerance'] + 1e-12
        checks.append({'name': expected['name'], 'passed': passed, 'normalized_value': value})
    if gold['status'] == 'MISSING':
        answer = None
    elif gold['status'] == 'AMBIGUOUS' and not checks:
        answer = None
    elif gold['status'] == 'AMBIGUOUS' and not response['outputs'] and response['clarification'].strip():
        answer = None
    else:
        answer = int(bool(checks) and all(x['passed'] for x in checks))
    # A correct selected result does not excuse contradictory auxiliary return fields.
    consistency = None
    net = by_name.get('net_holding_period_return') or by_name.get('cny_hedged_return')
    if net:
        rate = convert(net['value'], net['unit'], 'ratio')
        relationships = []
        if 'gross_growth_factor' in by_name:
            factor = by_name['gross_growth_factor']
            relationships.append(rate is not None and factor['unit'] == 'ratio' and abs(factor['value'] - 1 - rate) <= 1e-5)
        if 'return_rate_percent' in by_name:
            percent = by_name['return_rate_percent']
            relationships.append(rate is not None and percent['unit'] == 'percent' and abs(percent['value'] / 100 - rate) <= 1e-5)
        if relationships:
            consistency = all(relationships)
            if not consistency:
                answer = 0
    return answer, checks, consistency

def strict_value(values):
    if 0 in values:
        return False
    if any(value is None for value in values):
        return None
    return True

def score(predictions, golds, questions, reviews):
    if set(predictions) - set(golds) or set(reviews) - set(golds):
        raise ValueError('Unknown prediction/review ID')
    rows = []
    for ident, gold in golds.items():
        prediction = predictions.get(ident, {})
        truncated = prediction.get('finish_reason') in ['length', 'max_tokens']
        api_error = bool(prediction.get('error'))
        try:
            response = prediction.get('response')
            if isinstance(response, str):
                response = json.loads(response)
        except (ValueError, TypeError):
            response = None
        schema = valid_schema(response)
        delivered = bool(prediction) and schema and not truncated and not api_error
        answer, numeric, consistency = (None, [], None)
        quotes_ok = None
        if delivered:
            answer, numeric, consistency = numeric_checks(response, gold)
            quotes_ok = bool(response['evidence']) and all(x['quote'].strip() and x['quote'] in questions[ident]['passage'] for x in response['evidence'])
        row = dict(id=ident, pair_id=gold['pair_id'], variant=gold['variant'],
                   missing_submission=not bool(prediction), truncated=truncated, api_error=api_error,
                   schema_valid=schema, delivered=delivered,
                   predicted_status=response['status'] if schema else None, gold_status=gold['status'],
                   status_correct=int(delivered and response['status'] == gold['status']),
                   answer_correct=answer, evidence_correct=None, action_correct=None,
                   numeric_checks=numeric, return_consistent=consistency, exact_quote_check=quotes_ok,
                   manual_overrides={})
        review = reviews.get(ident, {})
        for field in ['answer_correct', 'evidence_correct', 'action_correct']:
            if field in review:
                if type(review[field]) is not int or review[field] not in [0, 1]:
                    raise ValueError(f'{ident}: review {field} must be integer 0 or 1')
                row[field] = review[field]
                row['manual_overrides'][field] = review[field]
        values = [row[x] for x in ['status_correct', 'answer_correct', 'evidence_correct', 'action_correct']]
        row['rubric_total'] = sum(values) if all(x is not None for x in values) else None
        row['strict_pass'] = strict_value(values) if delivered else False
        rows.append(row)
    pairs = defaultdict(list)
    for row in rows:
        pairs[row['pair_id']].append(row)
    pair_results = []
    for ident, members in pairs.items():
        assert len(members) == 2
        pair_results.append(dict(pair_id=ident, label_pair_pass=all(x['status_correct'] for x in members),
                                 strict_pair_pass=strict_value([None if x['strict_pass'] is None else int(x['strict_pass']) for x in members])))
    f1s = []
    per_class = {}
    for status in STATUSES:
        tp = sum(x['status_correct'] for x in rows if x['gold_status'] == status)
        fp = sum(x['delivered'] and x['predicted_status'] == status and x['gold_status'] != status for x in rows)
        fn = sum(x['gold_status'] == status and not x['status_correct'] for x in rows)
        f1 = 2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0
        f1s.append(f1)
        per_class[status] = dict(tp=tp, fp=fp, fn=fn, f1=f1)
    summary = dict(items=len(rows), label_accuracy=sum(x['status_correct'] for x in rows)/len(rows),
                   macro_f1=sum(f1s)/4, per_class=per_class,
                   delivered=sum(x['delivered'] for x in rows), truncated=sum(x['truncated'] for x in rows),
                   api_errors=sum(x['api_error'] for x in rows), missing_submissions=sum(x['missing_submission'] for x in rows),
                   strict_item_pass=sum(x['strict_pass'] is True for x in rows),
                   strict_item_pending=sum(x['strict_pass'] is None for x in rows),
                   strict_pair_pass=sum(x['strict_pair_pass'] is True for x in pair_results),
                   strict_pair_pending=sum(x['strict_pair_pass'] is None for x in pair_results),
                   label_pair_pass=sum(x['label_pair_pass'] for x in pair_results))
    return dict(summary=summary, items=rows, pairs=pair_results)

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('predictions')
    parser.add_argument('--reviews')
    parser.add_argument('--output', default='scores.json')
    args = parser.parse_args()
    folder = Path(__file__).resolve().parent
    gold = read_records(folder/'answer_key.jsonl')
    questions = read_records(folder/'FinAnswerability_Contrast_v3_1_questions.jsonl')
    result = score(read_records(args.predictions), gold, questions,
                   read_records(args.reviews) if args.reviews else {})
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result['summary'], indent=2))
