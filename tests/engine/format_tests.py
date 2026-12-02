import copy
import json
import unittest
from datetime import date
from decimal import Decimal

import format_protocols
import harness
import report_documents


class StubSDK:
    def __init__(self, responses=()):
        self.responses = iter(responses)
        self.remaining_tokens = 32768
        self.requests = []
        self.notes = []

    def model(self, messages, max_tokens=None):
        self.requests.append(copy.deepcopy(messages))
        self.remaining_tokens -= 100
        return {'content': next(self.responses), 'error': None, 'finish_reason': 'stop'}

    def note(self, value):
        self.notes.append(value)


class FormatProtocolTests(unittest.TestCase):
    def test_record_schema_comes_from_final_contract_not_quoted_history(self):
        source = 'History: {"description_id":1,"answer":[]}\n# <输出格式>\n[{"描述编号":1,"answer":[]}]'
        result = harness.render_message_output('[{"描述编号":1,"answer":[2]}]', source)
        self.assertEqual(harness.message_format_errors(result, 'records', source), [])

    def test_encoded_record_string_does_not_select_inner_id_array(self):
        source = '# Output Format\n[{"description_id":1,"answer":[]}]'
        records = [{'description_id': 1, 'answer': [3]}, {'description_id': 2, 'answer': [1, 2]}]
        content = json.dumps({'checks': [], 'final_answer': json.dumps(records)})
        self.assertEqual(harness.render_message_output(content, source), records)
        broken_audit = '{"checks":[{"source_quote":"a "broken" quote"}],"final_answer":' + json.dumps(json.dumps(records)) + '}'
        self.assertEqual(harness.render_message_output(broken_audit, source), records)

    def test_record_alias_and_id_mapping_preserve_selected_answers(self):
        source = '# <输出格式>\n[{"描述编号":1,"answer":[]}]'
        self.assertEqual(harness.render_message_output('{"1":[2],"3":[]}', source),
                         [{'描述编号': 1, 'answer': [2]}, {'描述编号': 3, 'answer': []}])
        self.assertEqual(harness.render_message_output('[{"description_id":"1","answer":[2]}]', source),
                         [{'描述编号': 1, 'answer': [2]}])

    def test_undecided_records_can_only_be_omitted_when_contract_allows_it(self):
        source = '# <输出格式>\n无法对应时不必返回该描述\n[{"描述编号":1,"answer":[]}]'
        content = '{"1":null,"2":[3]}'
        self.assertEqual(harness.render_message_output(content, source), [{'描述编号': 2, 'answer': [3]}])
        required = source.replace('无法对应时不必返回该描述', 'Return all records.')
        self.assertTrue(harness.message_format_errors(harness.render_message_output(content, required), 'records', required))

    def test_record_recovery_does_not_use_checks_or_conflicting_fields(self):
        source = '# Output Format\n[{"description_id":1,"answer":[]}]'
        for content in ('{"checks":[{"item_id":"a","finding":"b"}],"final_answer":"unfinished',
                        '{"final_answer":[],"final_answer":[]} trailing'):
            self.assertIsNone(harness.render_message_output(content, source))

    def test_native_record_renderer_prevents_unnecessary_model_repair(self):
        source = '# <输出格式>\n[{"描述编号":1,"answer":[]}]'
        sdk = StubSDK(['{"1":[2]}'])
        self.assertEqual(json.loads(harness.solve_message_task([{'role': 'user', 'content': source}], sdk)),
                         [{'描述编号': 1, 'answer': [2]}])
        self.assertEqual(len(sdk.requests), 1)

    def test_calculation_template_isolation_preserves_decimal_convention_and_source(self):
        source = '### <Related Data>\nProfit is 10.\n### <User Question>\nRatio?\n### Output Format\n{"answer": <up to 4 decimal places; use percent only if formula multiplies by 100%>}'
        original = [{'role': 'user', 'content': source}]
        messages = format_protocols.calculation_messages(original, 'Internal plan.')
        self.assertIn('Profit is 10.', messages[1]['content'])
        self.assertNotIn('Output Format', messages[1]['content'])
        self.assertNotIn('"answer":', json.dumps(messages))
        self.assertIn('up to 4 decimal places', messages[-1]['content'])
        self.assertEqual(original[0]['content'], source)

    def test_aliases_keep_exact_source_binding(self):
        source = 'Revenue is 12. Equity is 48.'
        plan = {'name': 'answer', 'unit': 'number', 'expression': 'Revenue (2024)/2019 Equity',
                'inputs': [{'symbol': 'Revenue (2024)', 'quote': 'Revenue is 12.'},
                           {'symbol': '2019 Equity', 'quote': 'Equity is 48.'}]}
        normalized, aliases = format_protocols.normalize_calculation(plan)
        self.assertEqual(len(aliases), 2)
        self.assertEqual(harness.bound_calculation(normalized, source)['result'], '0.25')
        self.assertEqual(plan['expression'], 'Revenue (2024)/2019 Equity')
        normalized['inputs'][0]['quote'] = 'Revenue is 13.'
        with self.assertRaises(ValueError):
            harness.bound_calculation(normalized, source)

    def test_longest_alias_and_collision_safe(self):
        plan = {'expression': 'Total Assets / Assets-2024 + source_0',
                'inputs': [{'symbol': 'Total Assets', 'quote': 'Assets 2.'},
                           {'symbol': 'Assets-2024', 'quote': 'Assets 2.'},
                           {'symbol': 'source_0', 'quote': 'Assets 2.'}]}
        normalized, aliases = format_protocols.normalize_calculation(plan)
        self.assertEqual(aliases['Total Assets'], 'source_0_')
        self.assertEqual(normalized['expression'], 'source_0_ / source_1 + source_0')

    def test_numeric_and_operator_ambiguous_bindings_fail_closed(self):
        for names in (['2'], ['a-b', 'a', 'b'], ['round'], ['cash', 'cash']):
            with self.assertRaises(ValueError):
                format_protocols.normalize_calculation({'expression': '2', 'inputs': [{'symbol': name} for name in names]})

    def test_decimal_round_is_bounded_and_does_not_execute_code(self):
        self.assertEqual(harness.contract_calculate('round(2.675,2)'), Decimal('2.68'))
        self.assertEqual(harness.contract_calculate('round(2.665,2)'), Decimal('2.66'))
        self.assertEqual(harness.contract_calculate('round(125,-1)'), Decimal('120'))
        for expression in ('round(1,100)', 'round(1,1.5)', '__import__("os")', 'round(1,2,3)'):
            with self.assertRaises(ValueError):
                harness.contract_calculate(expression)

    def test_round_precision_literal_is_not_a_financial_operand(self):
        plan = {'name': 'answer', 'unit': 'number', 'expression': 'round(12/48,4)', 'inputs': []}
        self.assertEqual(harness.bound_calculation(plan, 'Profit is 12. Equity is 48.')['result'], '0.25')

    def test_native_boxes_do_not_parse_interval_as_json_list_or_call_twice(self):
        source = 'Return answer_boxed{50.00} and interval_boxed{[45,55]}.'
        sdk = StubSDK(['answer_boxed{40.00}\ninterval_boxed{[36,44]}'])
        result = harness.solve_message_task([{'role': 'user', 'content': source}], sdk)
        self.assertEqual(result, 'answer_boxed{40.00}\ninterval_boxed{[36,44]}')
        self.assertEqual(len(sdk.requests), 1)

    def test_exact_rule_repairs_endpoints_not_prediction(self):
        source = 'Closing price interval is [prediction × (1 − 1%), prediction × (1 + 1%)]. All prices have two decimal places. Return answer_boxed{} and interval_boxed{}.'
        result = harness.render_message_output('answer_boxed{14.14}\ninterval_boxed{[14.00,14.28]}', source)
        self.assertEqual(result, 'answer_boxed{14.14}\ninterval_boxed{[13.9986,14.2814]}')
        self.assertEqual(harness.message_format_errors(result, 'boxes', source), [])

    def test_examples_cannot_define_relative_interval_rule(self):
        source = 'Return two decimal prices, example interval_boxed{[47.50,52.50]} at significance=5%.'
        self.assertIsNone(format_protocols.interval_rule(source))
        self.assertEqual(format_protocols.render_boxes('answer_boxed{40.00}\ninterval_boxed{[36.00,44.00]}', source),
                         'answer_boxed{40.00}\ninterval_boxed{[36.00,44.00]}')

    def test_bounded_sentiment_keeps_compliant_narrow_interval_and_score(self):
        source = 'The specific score range is 0 to 100. Interval within the range of score*(1±10%).'
        result = format_protocols.render_boxes('answer_boxed{40.3}\ninterval_boxed{[39,41]}', source)
        self.assertEqual(result, 'answer_boxed{40.3}\ninterval_boxed{[39,41]}')
        bad = format_protocols.render_boxes('answer_boxed{140}\ninterval_boxed{[1,200]}', source)
        self.assertTrue(format_protocols.box_errors(bad, source))

    def test_invalid_final_output_is_not_silently_delivered(self):
        sdk = StubSDK(['garbage', 'garbage'])
        with self.assertRaisesRegex(ValueError, 'remains invalid'):
            harness.solve_message_task([{'role': 'user', 'content': 'Return {"answer": []}.'}], sdk)

    def test_false_missing_is_rechecked_with_same_source(self):
        source = '### <Formula List>\nratio=profit/equity\n### <Related Data>\nProfit is 12. Equity is 48.\n### <User Question>\nRatio?'
        sdk = StubSDK([json.dumps({'available': False, 'missing_inputs': ['equity']}),
                       json.dumps({'available': True, 'calculation': {'name': 'answer', 'unit': 'number',
                         'expression': 'profit/equity', 'inputs': [{'symbol': 'profit', 'quote': 'Profit is 12.'},
                                                                  {'symbol': 'equity', 'quote': 'Equity is 48.'}]}})])
        self.assertEqual(harness.solve_message_calculation([{'role': 'user', 'content': source}], sdk, source), {'answer': '0.25'})
        self.assertEqual(len(sdk.requests), 2)


class DocumentFormatTests(unittest.TestCase):
    def report(self):
        return '\n'.join(['INVESTMENT PORTFOLIO (UNAUDITED)', 'Example Fund', 'AS AT 31ST DECEMBER 2024',
            'Holdings    Fair value    % of net assets', 'Units    HKD',
            'ALPHA    2    40    4', 'INVESTMENT PORTFOLIO (UNAUDITED) (CONTINUED)',
            'Example Fund (continued)', 'AS AT 31ST DECEMBER 2024',
            'Holdings    Fair value    % of net assets', 'Units    HKD', 'BETA', ' STOCK    4    100    10',
            'STATEMENT OF MOVEMENTS IN INVESTMENT PORTFOLIO (UNAUDITED)', 'Example Fund',
            'FOR THE YEAR ENDED 31 DECEMBER 2024', 'Holdings', '2023    Additions    Disposals    2024',
            'ALPHA    4    -    2    2', 'BETA STOCK    2    3    1    4', 'SOLD    3    -    3    -',
            'PERFORMANCE RECORD', 'padding ' * 150])

    def test_complete_continuations_four_columns_and_exact_ranges(self):
        source = self.report()
        parsed = report_documents.parse(source)
        self.assertEqual(len(parsed['positions']), 2)
        self.assertEqual(len(parsed['movements']), 3)
        self.assertEqual(parsed['positions'][1]['label'], 'BETA STOCK')
        self.assertEqual(parsed['movements'][0]['corporate'], 0)
        for row in parsed['positions'] + parsed['movements']:
            self.assertTrue(all(0 <= start < end <= len(source) for start, end in row['source_ranges']))
        self.assertEqual(len(report_documents.catalog(source)), 2)

    def test_median_uses_derived_price_not_value_or_weight(self):
        public = {'text': self.report(), 'question': 'What was the median price per share at 31 December 2024?'}
        result = report_documents.solve(public)
        self.assertEqual(result['answer'], 22.5)
        self.assertEqual(result['audit']['selected_rows'], 2)

    def test_two_panes_use_right_label_origin_not_numeric_header_distance(self):
        source = '\n'.join(['PORTFOLIO STATEMENT (UNAUDITED)', 'AS AT 31 JULY 2024',
            '          Holdings'.ljust(85) + 'Holdings',
            '          Fair value'.ljust(85) + 'Fair value',
            'LEFT BOND 2% 31Jul2026    100    90    1'.ljust(60) + 'RIGHT BOND 3% 31Jul2027    200    190    2',
            ' '.ljust(60) + 'OTHER BOND 4% 31Jul2028    300    290    3', 'PERFORMANCE RECORD', 'padding ' * 150])
        parsed = report_documents.parse(source)
        self.assertEqual([row['issuer'] for row in parsed['positions']], ['LEFT BOND', 'RIGHT BOND', 'OTHER BOND'])
        self.assertEqual(parsed['source_sections'][0]['panes'], 2)

    def test_movement_and_multiple_funds_fail_closed(self):
        with self.assertRaises(ValueError):
            report_documents.parse(self.report().replace('BETA STOCK    2    3    1    4', 'BETA STOCK    2    3    1    9'))
        with self.assertRaises(ValueError):
            report_documents.parse(self.report().replace('Example Fund (continued)', 'Other Fund'))

    def test_dates_and_actual_365_xirr(self):
        self.assertEqual(report_documents.dates('31st December 2024 and December 31, 2024'), [date(2024, 12, 31)] * 2)
        self.assertAlmostEqual(float(report_documents.xirr([(date(2023, 1, 1), Decimal(-100)),
                                                           (date(2024, 1, 1), Decimal(110))])), .1, places=10)

    def test_senior_coupon_uses_selected_period_and_excludes_facility(self):
        source = 'Table:\n | 2024 | 2023\nFacility | 900 | 900\n$100 2.000% senior notes due 2027 | 100 | 200\n$300 4.000% senior notes due 2028 | 300 | —\nTotal debt | 1300 | 1100\n\nText: debt note'
        result = report_documents.solve({'text': source, 'question': 'What was the principal-weighted average coupon rate of senior notes at December 31, 2024, in percent?'})
        self.assertEqual(result['answer'], 3.5)
        self.assertEqual(result['audit']['selected_rows'], 2)

    def test_fx_absolute_strict_comparison_requires_both_periods(self):
        source = '\n'.join(['Foreign exchange risk (summary)', '31 December 2024    31 December 2023',
            'in millions of local currency    EUR    SGD    EUR    SGD', 'Gross exposure    (100)    (200)    (50)    (70)',
            'Forward exchange', 'contracts    110    200    60    80'])
        question = 'For how many currencies did forward exchange contracts exceed gross exposure in absolute size at both 31 December 2023 and 31 December 2024?'
        result = report_documents.solve({'text': source, 'question': question})
        self.assertEqual(result['answer'], 1)
        self.assertEqual(result['audit']['selected_rows'], 2)
