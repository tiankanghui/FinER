import copy
import json
import unittest
from decimal import Decimal

import harness
import financial_tools
import corporate_metrics
from enterprise_tests import EnterpriseTests
import report_calculations
from targeted_tests import TargetedTests
from format_tests import FormatProtocolTests, DocumentFormatTests
from semantic_tests import SourceSemanticTests
from quarter_tests import QuarterComparisonTests
from source_scale_tests import SourceScaleTests
from period_tests import SourcePeriodTests, LabelledCalculationTests, StatutoryTaxTests
from record_tests import TrailingRecordTests
from protocol_scope_tests import ProgramProtocolTests, DialoguePeriodTests, DialogueScopeRegressionTests


class FakeSDK:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.remaining_tokens = 32768
        self.requests = []
        self.notes = []

    def model(self, messages, max_tokens=None):
        if not messages or max_tokens > self.remaining_tokens:
            raise AssertionError('Invalid model request')
        self.requests.append(copy.deepcopy(messages))
        self.remaining_tokens -= 100
        return {'content': next(self.responses), 'error': None, 'finish_reason': 'stop', 'remaining_tokens': self.remaining_tokens}

    def note(self, value):
        self.notes.append(value)


class HarnessTests(unittest.TestCase):
    def test_disconnected_initial_program_receives_executable_repair_feedback(self):
        initial = {'answer': '-400', 'program': 'subtract(12,16), divide(#0,16), multiply(#0,100)'}
        public = {'question': 'What was the percentage change?', 'instruction': 'Return {"answer":"", "program":""}'}
        sdk = FakeSDK(['{"accepted":false,"facts":["Amounts are 12 and 16"]}',
                       '{"accepted":false,"expression":"(12-16)/16","facts":["Amounts are 12 and 16"]}'])
        result = harness.review_program_result(initial, public, [], sdk)
        self.assertEqual(result['answer'], '-0.25')
        self.assertEqual(len(sdk.requests), 2)
        feedback = sdk.requests[1][-1]['content']
        self.assertIn('ZERO-BASED', feedback)
        self.assertIn('"reference": "#1"', feedback)
        self.assertIn('"executed_result": "-0.25"', feedback)
        self.assertEqual(initial['answer'], '-400')

    def test_disconnected_program_is_repaired_even_after_incorrect_acceptance(self):
        initial = {'answer': '-400', 'program': 'subtract(12,16), divide(#0,16), multiply(#0,100)'}
        public = {'question': 'What was the percentage change?'}
        sdk = FakeSDK(['{"accepted":true}', '{"accepted":false,"program":"subtract(12,16), divide(#0,16)"}'])
        self.assertEqual(harness.review_program_result(initial, public, [], sdk)['answer'], '-0.25')

    def test_disconnected_program_repairs_are_bounded_and_never_guess_references(self):
        initial = {'answer': '-400', 'program': 'subtract(12,16), divide(#0,16), multiply(#0,100)'}
        public = {'question': 'What was the percentage change?'}
        sdk = FakeSDK(['{"accepted":false,"facts":[]}',
                       '{"accepted":false,"program":"subtract(12,16), divide(#0,16), multiply(#0,100)"}'])
        self.assertEqual(harness.review_program_result(initial, public, [], sdk), initial)
        self.assertEqual(len(sdk.requests), 2)
        self.assertTrue(any(note.get('bounded_attempts_exhausted') for note in sdk.notes))

    def test_connected_initial_program_does_not_trigger_extra_review_sampling(self):
        initial = {'answer': '-0.25', 'program': 'subtract(12,16), divide(#0,16)'}
        public = {'question': 'What was the percentage change?'}
        for response in ('{"accepted":true}', '{"accepted":false,"facts":[]}', 'Malformed reviewer output'):
            sdk = FakeSDK([response])
            self.assertEqual(harness.review_program_result(initial, public, [], sdk), initial)
            self.assertEqual(len(sdk.requests), 1)

    def test_source_year_percentage_change_reads_multilevel_amount_columns(self):
        public = {'question': 'What is the percentage change in inventory between 2020 and 2021?'}
        table = [['', 'For the Years', '', 'Ended December 31', ''], ['', '2021', '', '2020(1)', ''],
                 ['Inventory', '90', '45%', '100', '40%']]
        result = report_calculations.percentage_change(public, [table])
        self.assertEqual(Decimal(result['result']), Decimal('-10'))
        self.assertEqual(result['source_columns'], [3, 1])
        self.assertEqual(result['source_cells'], ['100', '90'])
        self.assertEqual(result['model_calls'], 0)

    def test_source_year_percentage_change_respects_explicit_direction(self):
        table = [['', '2020', '2021'], ['Inventory', '100', '90']]
        public = {'question': 'What is the percentage change in inventory from 2021 to 2020?'}
        result = report_calculations.percentage_change(public, [table])
        self.assertGreater(Decimal(result['result']), 0)
        self.assertEqual(result['start_year'], '2021')
        self.assertEqual(result['end_year'], '2020')

    def test_source_year_percentage_change_rejects_ambiguous_and_missing_data(self):
        public = {'question': 'What is the percentage change in inventory between 2020 and 2021?'}
        table = [['', '2020', '2021'], ['Inventory', '100', '90']]
        self.assertIsNone(report_calculations.percentage_change(public, [table, table]))
        for cells in (['0', '90'], ['—', '90'], ['$100', '€90'], ['100%', '90']):
            bad = [['', '2020', '2021'], ['Inventory'] + cells]
            self.assertIsNone(report_calculations.percentage_change(public, [bad]))
        duplicate = [['', '2020', '2021'], ['Inventory', '100', '90'], ['Inventory', '100', '90']]
        self.assertIsNone(report_calculations.percentage_change(public, [duplicate]))

    def test_source_year_percentage_change_does_not_guess_formulas_or_periods(self):
        table = [['', '2020', '2021'], ['Inventory', '100', '90']]
        for question in ('How did inventory change from 2020 to 2021?',
                         'What is the absolute change in inventory between 2020 and 2021?',
                         'What is the percentage change in adjusted inventory between 2020 and 2021?',
                         'What is the percentage change in inventory between 2020 and 2021 and 2022?',
                         'What is the percentage change in inventory between 2020 and 2020?'):
            self.assertIsNone(report_calculations.percentage_change({'question': question}, [table]))
        quarter = [['', 'Three months ended', ''], ['', '2020', '2021'], ['Inventory', '100', '90']]
        self.assertIsNone(report_calculations.percentage_change({'question': 'What is the percentage change in inventory between 2020 and 2021?'}, [quarter]))

    def test_source_year_percentage_change_is_a_real_zero_call_tool(self):
        instruction = 'Return {"answer":"", "scale":""}. Give the final number to two decimal places when rounding is needed.'
        public = {'instruction': instruction, 'question': 'What is the percentage change in inventory between 2020 and 2021?',
                  'tables': [[['', '2020', '2021'], ['Inventory', '137', '125']]]}
        sdk = FakeSDK([])
        result = harness.solve({'public': public, 'messages': [{'role': 'system', 'content': instruction}]}, sdk)
        self.assertEqual(result, {'answer': '-8.76', 'scale': 'percent'})
        self.assertEqual(sdk.requests, [])
        self.assertTrue(any(note.get('tool') == 'source_year_percentage_change' for note in sdk.notes))

    def test_multiple_numeric_spans_preserve_thousands_and_requested_order(self):
        public = {'instruction': 'Return {"answer":"", "scale":""}. For multiple extracted spans, answer must be a list of strings.',
                  'question': 'What were the balances in 2020, 2021 and 2022 respectively?'}
        sdk = FakeSDK([])
        value = {'answer': '10,000; 11,500; 9,700', 'scale': 'million'}
        self.assertEqual(harness.render_multiple_numeric_spans(value, public, sdk),
                         {'answer': ['10,000', '11,500', '9,700'], 'scale': 'million'})
        self.assertEqual(value['answer'], '10,000; 11,500; 9,700')
        self.assertEqual(sdk.requests, [])

    def test_multiple_numeric_spans_do_not_reinterpret_prose_or_comma_delimiters(self):
        public = {'instruction': 'Return {"answer":"", "scale":""}. For multiple extracted spans, answer must be a list of strings.',
                  'question': 'What were the balances in 2020, 2021 and 2022 respectively?'}
        sdk = FakeSDK([])
        for answer in ('10,000, 11,500, 9,700', 'operating activities; investing activities', '10; unknown', ['10', '11']):
            value = {'answer': answer, 'scale': ''}
            self.assertEqual(harness.render_multiple_numeric_spans(value, public, sdk), value)
        value = {'answer': '10; 11', 'scale': ''}
        self.assertEqual(harness.render_multiple_numeric_spans(value, dict(public, question='What was the total balance?'), sdk), value)

    def test_multiple_numeric_spans_apply_at_the_native_output_guard(self):
        instruction = 'Return {"answer":"", "scale":""}. For multiple extracted spans, answer must be a list of strings.'
        observation = {'messages': [{'role': 'system', 'content': instruction}],
                       'public': {'instruction': instruction, 'question': 'What were the balances in 2020 and 2021 respectively?'}}
        sdk = FakeSDK(['{"answer":"10,000; 11,500","scale":"million"}'])
        self.assertEqual(harness.solve(observation, sdk), {'answer': ['10,000', '11,500'], 'scale': 'million'})
        self.assertEqual(len(sdk.requests), 1)

    def test_scaled_final_precision_obeys_public_arithmetic_contract(self):
        public = {'instruction': 'Return {"answer":"", "scale":""}. Give the final number to two decimal places when rounding is needed.'}
        sdk = FakeSDK([])
        value = {'answer': '1.125', 'scale': 'percent'}
        tool = {'expression': '1.250-0.125', 'result': '1.125'}
        result = harness.render_scaled_calculation(value, public, tool, sdk)
        self.assertEqual(result, {'answer': '1.13', 'scale': 'percent'})
        self.assertEqual(value['answer'], '1.125')
        self.assertEqual(tool['result'], '1.125')
        self.assertEqual(len(sdk.requests), 0)

    def test_scaled_final_precision_preserves_extractions_and_other_contracts(self):
        public = {'instruction': 'Return {"answer":"", "scale":""}. Give the final number to two decimal places when rounding is needed.'}
        value = {'answer': '1.125', 'scale': 'percent'}
        sdk = FakeSDK([])
        for tool in (None, {}, {'expression': '1.125'}):
            self.assertEqual(harness.render_scaled_calculation(value, public, tool, sdk), value)
        tool = {'expression': '1.250-0.125'}
        for instruction in ('Return {"answer":"", "scale":""}', 'Return {"answer":"", "program":""}. Give the final number to two decimal places when rounding is needed.'):
            self.assertEqual(harness.render_scaled_calculation(value, {'instruction': instruction}, tool, sdk), value)
        self.assertEqual(sdk.notes, [])

    def test_scaled_final_precision_does_not_invent_or_parse_spans(self):
        public = {'instruction': 'Return {"answer":"", "scale":""}. Give the final number to two decimal places when rounding is needed.'}
        sdk = FakeSDK([])
        tool = {'expression': '1.250-0.125'}
        for answer in ('', 'unknown', '1.125%', '1.125 million', 'NaN', ['1.125', '0.125']):
            value = {'answer': answer, 'scale': ''}
            self.assertEqual(harness.render_scaled_calculation(value, public, tool, sdk), value)

    def test_scaled_final_precision_keeps_exact_values_and_negative_sign(self):
        public = {'instruction': 'Return {"answer":"", "scale":""}. Give the final number to two decimal places when rounding is needed.'}
        sdk = FakeSDK([])
        tool = {'query': {'operation': 'sum'}}
        for answer in ('0', '12', '1.25', '1.250'):
            value = {'answer': answer, 'scale': 'million'}
            self.assertEqual(harness.render_scaled_calculation(value, public, tool, sdk), value)
        result = harness.render_scaled_calculation({'answer': '-1.125', 'scale': 'million'}, public, tool, sdk)
        self.assertEqual(result, {'answer': '-1.13', 'scale': 'million'})

    def test_scaled_calculator_final_precision_is_applied_after_inference(self):
        instruction = 'Return {"answer":"", "scale":""}. Give the final number to two decimal places when rounding is needed.'
        observation = {'messages': [{'role': 'system', 'content': instruction}, {'role': 'user', 'content': 'Find the difference between 2.375% and 0.250%.'}],
                       'public': {'instruction': instruction, 'question': 'Find the difference between the rates.'}}
        sdk = FakeSDK(['{"expression":"2.375-0.250","unit":"percent","evidence":["2.375%","0.250%"]}',
                       '{"answer":"2.125","scale":"percent"}'])
        result = harness.solve(observation, sdk)
        self.assertEqual(result, {'answer': '2.13', 'scale': 'percent'})
        self.assertEqual(len(sdk.requests), 2)
        self.assertIn('"result": "2.125"', sdk.requests[1][-1]['content'])
        self.assertTrue(any(note.get('tool') == 'public_final_precision_renderer' for note in sdk.notes))

    def test_scaled_percent_rate_difference_is_not_a_zero_to_one_fraction(self):
        plan={'expression':'0.01250-0.00125','unit':'percent','evidence':['1.250%','0.125%']}
        self.assertEqual(harness.scaled_percent_amount(Decimal('0.01125'),plan),Decimal('1.13'))

    def test_scaled_percent_simple_ratio_is_converted_once(self):
        plan={'expression':'(12-16)/16','unit':'percent','evidence':['12','16']}
        self.assertEqual(harness.scaled_percent_amount(Decimal('-0.25'),plan),Decimal('-25'))
        displayed=dict(plan,expression='(12-16)/16*100')
        self.assertEqual(harness.scaled_percent_amount(Decimal('-25'),displayed),Decimal('-25'))

    def test_scaled_percent_does_not_rescale_already_displayed_source_rates(self):
        plan={'expression':'1.250-0.125','unit':'percent','evidence':['1.250%','0.125%']}
        self.assertEqual(harness.scaled_percent_amount(Decimal('1.125'),plan),Decimal('1.125'))
        self.assertEqual(harness.scaled_percent_amount(Decimal('0.25'),dict(plan,expression='0.25',evidence=['0.25%'])),Decimal('0.25'))

    def test_non_percent_native_units_keep_the_original_amount(self):
        self.assertEqual(harness.scaled_percent_amount(Decimal('0.25'),{'expression':'12/48','unit':'million'}),Decimal('0.25'))

    def test_scaled_calculator_passes_explicit_final_display_units_to_the_model(self):
        instruction='Return {"answer":"...","scale":""}'
        observation={'messages':[{'role':'system','content':instruction}], 'public':{'instruction':instruction,'question':'Difference between the two fee rates?'}}
        sdk=FakeSDK(['{"expression":"0.0175-0.0025","unit":"percent","evidence":["1.75%","0.25%"]}','{"answer":"1.5","scale":"percent"}'])
        result=harness.solve(observation,sdk)
        self.assertEqual(result,{'answer':'1.5','scale':'percent'})
        self.assertIn('percentage_points',sdk.requests[1][-1]['content'])
    def metric_source(self,question,formula,rows):
        return '### <公式列表>\n'+formula+'\n### <相关数据>\n'+rows+'\n### <用户问题>\n'+question+'\n### 输出格式\n{"answer":0.1234}'

    def test_corporate_roe_uses_source_units_and_prior_year_equity(self):
        rows='|股票代码|股票简称|2024年报净利润|2023年报所有者权益合计|2024年报所有者权益合计|\n|---|---|---|---|---|\n|600001.SH|甲公司|0.2亿元|80百万元|12000万元|'
        source=self.metric_source('甲公司2024年净资产收益率是多少','净资产收益率 = 净利润 / 平均股东权益',rows)
        result=corporate_metrics.solve(source)
        self.assertEqual(result['answer'],'0.2')
        self.assertEqual(len(result['source_cells']),3)

    def test_corporate_roe_missing_beginning_equity_declines_without_guess(self):
        rows='|股票简称|2024年报净利润|2024年报所有者权益合计|\n|---|---|---|\n|甲公司|12万元|120万元|'
        source=self.metric_source('甲公司2024年净资产收益率','净资产收益率 = 净利润 / 平均股东权益',rows)
        self.assertIsNone(corporate_metrics.solve(source))

    def test_corporate_turnover_days_read_the_given_day_count(self):
        rows='|股票简称|2024年报存货周转率|\n|---|---|\n|甲公司|6|'
        for days,answer in [(360,'60'),(365,'60.8333')]:
            source=self.metric_source('甲公司2024年存货周转天数','存货周转天数 = '+str(days)+' / 存货周转率',rows)
            self.assertEqual(corporate_metrics.solve(source)['answer'],answer)

    def test_corporate_metrics_reject_foreign_currency_mixing_and_entity_comparison(self):
        rows='|股票简称|2024年报流动资产合计|2024年报流动负债合计|\n|---|---|---|\n|甲公司|12 dollars|6元|\n|乙公司|36元|6元|'
        formula='流动比率 = 流动资产合计 / 流动负债合计'
        self.assertIsNone(corporate_metrics.solve(self.metric_source('甲公司2024年流动比率',formula,rows)))
        self.assertIsNone(corporate_metrics.solve(self.metric_source('甲公司和乙公司2024年流动比率比较',formula,rows)))

    def test_corporate_calculator_does_not_call_the_model_when_inputs_are_complete(self):
        rows='|股票简称|2024年报流动资产合计|2024年报流动负债合计|\n|---|---|---|\n|甲公司|12万元|6万元|'
        source=self.metric_source('甲公司2024年流动比率','流动比率 = 流动资产合计 / 流动负债合计',rows)
        sdk=FakeSDK([])
        self.assertEqual(harness.solve_message_calculation([],sdk,source),{'answer':'2'})
        self.assertEqual(sdk.requests,[])

    def test_corporate_metrics_do_not_override_changed_public_formulas(self):
        rows='|股票简称|2024年报流动资产合计|2024年报流动负债合计|2024年报资产总计|\n|---|---|---|---|\n|甲公司|12万元|6万元|24万元|'
        source=self.metric_source('甲公司2024年流动比率','流动比率 = 流动资产合计 / 资产总计',rows)
        self.assertIsNone(corporate_metrics.solve(source))

    def test_corporate_days_can_invert_the_supplied_cash_cycle_identity(self):
        rows='|股票简称|应收账款[20231231]|应收账款[20241231]|应付账款[20231231]|应付账款[20241231]|营业收入[20241231]|营业成本[20241231]|现金循环周期[20241231]|\n|---|---|---|---|---|---|---|---|\n|甲公司|100元|100元|50元|50元|600元|360元|40|'
        formula='存货周转天数 = 360 / 存货周转率\n应收账款周转率 = 营业收入 / 平均应收账款\n应付账款周转率 = 营业成本 / 平均应付账款\n应收账款周转天数 = 360 / 应收账款周转率\n应付账款周转天数 = 360 / 应付账款周转率\n现金循环周期 = 应收账款周转天数 + 存货周转天数 - 应付账款周转天数'
        result=corporate_metrics.solve(self.metric_source('甲公司2024年存货周转天数',formula,rows))
        self.assertEqual(result['answer'],'30')

    def test_corporate_currency_specific_magnitudes_do_not_assume_foreign_exchange(self):
        self.assertEqual(corporate_metrics.source_value('0.2亿美元',''),(Decimal('20000000'),'USD'))
        self.assertEqual(corporate_metrics.source_value('2百万港元',''),(Decimal('2000000'),'HKD'))
        rows='|股票简称|2024年报流动资产合计|2024年报流动负债合计|\n|---|---|---|\n|甲公司|12美元|6元|'
        source=self.metric_source('甲公司2024年流动比率','流动比率 = 流动资产合计 / 流动负债合计',rows)
        self.assertIsNone(corporate_metrics.solve(source))
        source=self.metric_source('如果甲公司资产减半，2024年流动比率多少','流动比率 = 流动资产合计 / 流动负债合计',rows)
        self.assertIsNone(corporate_metrics.solve(source))
    def test_review_lineage_requires_all_intermediates_to_reach_final_output(self):
        harness.require_review_lineage('subtract(13,17), divide(#0,17)')
        harness.require_review_lineage('12')
        for program in ['subtract(13,17), divide(#0,17), multiply(#0,100)', 'add(1,2), subtract(13,17)', 'divide(#0,17)']:
            with self.assertRaises(ValueError):
                harness.require_review_lineage(program)

    def test_bad_review_reference_keeps_the_valid_initial_calculation(self):
        public={'question':'What percentage change was there?', 'instruction':'Return {"answer":"...","program":"..."}'}
        initial={'answer':'-0.25','program':'subtract(12,16), divide(#0,16)'}
        sdk=FakeSDK(['{"accepted":false,"program":"subtract(12,16), divide(#0,16), multiply(#0,100)"}'])
        self.assertEqual(harness.review_program_result(initial,public,[],sdk),initial)

    def test_temporal_change_preserves_source_sign_and_column_order(self):
        for header,values in [(['2024','2023'],['-4.2','2.3']),(['2023','2024'],['2.3','-4.2'])]:
            public={'question':'Net change in diluted earnings between 2023 and 2024?', 'tables':[[['year']+header,['diluted earnings']+values]]}
            result=harness.enforce_temporal_source_change({'answer':'6.5','program':'subtract(2.3,-4.2)'},public,FakeSDK([]))
            self.assertEqual(result,{'answer':'-6.5','program':'subtract(-4.2, 2.3)'})

    def test_temporal_change_respects_explicit_reverse_direction(self):
        public={'question':'Net change in earnings from 2024 to 2023?', 'tables':[[['year','2024','2023'],['earnings','12','18']]]}
        result=harness.enforce_temporal_source_change({'answer':'-6','program':'subtract(12,18)'},public,FakeSDK([]))
        self.assertEqual(result['answer'],'6')

    def test_temporal_growth_ratio_uses_original_start_year_denominator(self):
        public={'question':'Percentage change in revenue from 2023 to 2024?', 'tables':[[['year','2024','2023'],['revenue','12','16']]]}
        result=harness.enforce_temporal_source_change({'answer':'0.25','program':'subtract(16,12), divide(#0,16)'},public,FakeSDK([]))
        self.assertEqual(result['answer'],'-0.25')

    def test_temporal_guard_does_not_guess_unstated_scope_or_wrong_metric(self):
        public={'question':'Net change in revenue between 2023 and 2024?', 'tables':[[['year','2024','2023'],['revenue','12','16']]]}
        initial={'answer':'6','program':'subtract(18,12)'}
        self.assertEqual(harness.enforce_temporal_source_change(initial,public,FakeSDK([])),initial)
        matching={'answer':'4','program':'subtract(16,12)'}
        for question in ['Net change in revenue?', 'Absolute net change in revenue between 2023 and 2024?', 'Net change in operating profit between 2023 and 2024?']:
            self.assertEqual(harness.enforce_temporal_source_change(matching,dict(public,question=question),FakeSDK([])),matching)

    def test_temporal_guard_rejects_ambiguous_source_rows(self):
        table=[['year','2024','2023'],['earnings','12','16']]
        public={'question':'Net change in earnings between 2023 and 2024?','tables':[table,copy.deepcopy(table)]}
        initial={'answer':'4','program':'subtract(16,12)'}
        self.assertEqual(harness.enforce_temporal_source_change(initial,public,FakeSDK([])),initial)

    def test_recovery_preserves_rejected_review_calculation_not_prose(self):
        content='{"accepted":false,"facts":["Net change is negative.","expression":"subtract(-4.2, 2.3)","program":"subtract(-4.2, 2.3)"}'
        self.assertEqual(harness.recover_program_review(content), {'accepted':False,'expression':'subtract(-4.2, 2.3)','program':'subtract(-4.2, 2.3)','facts':[]})

    def test_review_recovery_rejects_ambiguous_nested_or_non_string_fields(self):
        for content in ['{"accepted":false,"accepted":true,"expression":"1+2"}',
                        '{"evidence":{"accepted":false,"expression":"1+2"}}',
                        '{"accepted":false,"expression":12}',
                        '{"accepted":true,"expression":"1+2"}',
                        '{"accepted":false,"program":""}',
                        '{"accepted":falsehood,"expression":"1+2"}']:
            self.assertIsNone(harness.recover_program_review(content))

    def test_review_recovery_ignores_field_names_inside_quoted_evidence(self):
        content=json.dumps({'facts':['\"accepted\":false,\"expression\":\"1+2\"']})
        self.assertIsNone(harness.recover_program_review(content))

    def test_malformed_review_is_executed_with_original_native_program(self):
        public={'question':'Net change between two years?', 'instruction':'Return {"answer":"...","program":"..."}'}
        sdk=FakeSDK(['{"accepted":false,"facts":["negative","expression":"subtract(-4.2, 2.3)","program":"subtract(-4.2, 2.3)"}'])
        result=harness.review_program_result({'answer':'6.5','program':'subtract(2.3,-4.2)'},public,[],sdk)
        self.assertEqual(result,{'answer':'-6.5','program':'subtract(-4.2, 2.3)'})
        self.assertTrue(any(note.get('tool')=='program_review_field_recovery' for note in sdk.notes))

    def test_unrecognized_program_alias_does_not_bypass_repair(self):
        with self.assertRaises(ValueError):
            harness.financial_expression_program('plus(14, 42), dividing(14, #0)',{})

    def test_formula_planning_preserves_evidence_but_isolates_final_template(self):
        source='### <Formula List>\nratio = profit/equity\n### <Related Data>\nprofit is 12; equity is 48\n### <User Question>\nCompany ratio in 2024\n### Output Format\n{"answer":0.1234}'
        sdk=FakeSDK(['{"available":true,"calculation":{"name":"answer","unit":"number","expression":"12/48","inputs":[]}}'])
        self.assertEqual(harness.solve_message_calculation([{'role':'user','content':source}],sdk,source),{'answer':'0.25'})
        self.assertNotIn('"answer":0.1234',sdk.requests[0][1]['content'])
        self.assertIn('ratio = profit/equity',sdk.requests[0][1]['content'])

    def test_signed_source_aggregate_expansion_is_bounded(self):
        public={'question':'Three year total accumulated loss?', 'tables':[[['millions','2023','2022','2021'],['accumulated loss','-12','-15','-18']]]}
        steps=['add(12,15)']+['add(#'+str(index-1)+',#'+str(index-1)+')' for index in range(1,20)]
        value={'answer':'unknown','program':', '.join(steps)}
        self.assertEqual(harness.enforce_signed_row_total(value,public,FakeSDK([])),value)

    def test_signed_source_total_recomputes_accounting_losses(self):
        public={'question':'What was the three year total accumulated loss?',
                'tables':[[['millions','2023','2022','2021'],['accumulated loss','-12 ( 12 )','-15 ( 15 )','-18 ( 18 )']]]}
        value={'answer':'45','program':'add(12, 15), add(#0, 18)'}
        result=harness.enforce_signed_row_total(value,public,FakeSDK([]))
        self.assertEqual(result,{'answer':'-45','program':'table_sum(accumulated loss, none)'})

    def test_signed_source_total_does_not_expand_a_partial_period_or_absolute_target(self):
        table=[[['millions','2023','2022','2021'],['accumulated loss','-12','-15','-18']]]
        value={'answer':'45','program':'add(12, 15), add(#0, 18)'}
        for question in ['What was accumulated loss in 2022?','What was the absolute three year total accumulated loss?']:
            self.assertEqual(harness.enforce_signed_row_total(value,{'question':question,'tables':table},FakeSDK([])),value)

    def test_signed_source_total_requires_actual_operand_magnitudes(self):
        public={'question':'Three year total accumulated loss?', 'tables':[[['millions','2023','2022','2021'],['accumulated loss','-12','-15','-18']]]}
        value={'answer':'46','program':'add(13, 15), add(#0, 18)'}
        self.assertEqual(harness.enforce_signed_row_total(value,public,FakeSDK([])),value)

    def test_scaled_numeric_spans_convert_without_changing_values(self):
        value={'answer':[12,15.5],'scale':'million'}
        self.assertEqual(harness.final_output_value(value,'scaled',set(value)),{'answer':['12','15.5'],'scale':'million'})

    def test_scaled_empty_answer_is_retained_as_unanswered_not_fake_zero(self):
        public={'instruction':'{"answer":"...","scale":""}'}
        for answer in [None,[], '']:
            value={'answer':answer,'scale':''}
            result=harness.guard_final_output(value,{'public':public},FakeSDK([]))
            self.assertEqual(result,{'answer':'','scale':''})

    def test_program_fraction_contract_preserves_source_operands(self):
        public={'instruction':'Report percentage ratios as fractions, not multiplied by 100','question':'What percentage of the total was the expense?'}
        value={'answer':'25','program':'divide(30, 120), multiply(#0, const_100)'}
        result=harness.enforce_program_convention(value,public,FakeSDK([]))
        self.assertEqual(result,{'answer':'0.25','program':'divide(30, 120)'})

    def test_program_growth_fraction_removes_display_only(self):
        public={'instruction':'Report growth rates as fractions, not multiplied by 100','question':'What was the growth rate?'}
        value={'answer':'10','program':'subtract(110, 100), divide(#0, 100), multiply(100, #1)'}
        self.assertEqual(harness.enforce_program_convention(value,public,FakeSDK([]))['answer'],'0.1')

    def test_program_fraction_guard_does_not_reinterpret_cash_or_basis_points(self):
        value={'answer':'25','program':'divide(30, 120), multiply(#0, 100)'}
        for question in ['What was the cash payment for the percentage allocation?','What was the difference in percentage points?']:
            public={'instruction':'Report percentage ratios as fractions, not multiplied by 100','question':question}
            self.assertEqual(harness.enforce_program_convention(value,public,FakeSDK([])),value)

    def test_program_fraction_guard_keeps_complex_unit_conversions(self):
        public={'instruction':'Report percentage ratios as fractions, not multiplied by 100','question':'What percentage of the total?'}
        value={'answer':'25','program':'multiply(30, 1000), divide(#0, 120000), multiply(#1, 100)'}
        self.assertEqual(harness.enforce_program_convention(value,public,FakeSDK([])),value)

    def test_explained_numeric_answer_is_lossless_text_not_a_new_calculation(self):
        public={'instruction':'{"answer":"...","explanation":"..."}'}
        value={'answer':1250.5,'explanation':['Balance sheet','Amounts in CNY']}
        sdk=FakeSDK([])
        result=harness.guard_final_output(value,{'public':public},sdk)
        self.assertEqual(result,{'answer':'1250.5','explanation':'Balance sheet\nAmounts in CNY'})
        self.assertEqual(sdk.requests,[])

    def test_numeric_reasoning_and_unit_are_text_without_changing_answer(self):
        public={'instruction':'{"answer": <number>,"unit":"...","reasoning":"..."}'}
        value={'answer':12,'unit':['million','CNY'],'reasoning':['Line one','Line two']}
        result=harness.guard_final_output(value,{'public':public},FakeSDK([]))
        self.assertEqual(result['answer'],12)
        self.assertEqual(result['unit'],'million\nCNY')
        self.assertEqual(result['reasoning'],'Line one\nLine two')

    def test_answerability_singletons_and_status_spelling_preserve_decision(self):
        public={'instruction':'status outputs missing_inputs clarification correction evidence'}
        value={'status':' false premise ','outputs':{'name':'net_profit','value':12,'unit':'CNY','internal_note':'extra'},'missing_inputs':'','clarification':None,'correction':['Correct the premise'],'evidence':{'quote':'Source amount 12','reasoning':'The supplied amount','source':'passage'}}
        result=harness.guard_final_output(value,{'public':public},FakeSDK([]))
        self.assertEqual(result['status'],'FALSE_PREMISE')
        self.assertEqual(result['outputs'],[{'name':'net_profit','value':12,'unit':'CNY'}])
        self.assertEqual(result['evidence'],[{'quote':'Source amount 12','reasoning':'The supplied amount'}])
        self.assertEqual(result['missing_inputs'],[])

    def test_numeric_answer_list_not_coerced_to_a_fabricated_number(self):
        public={'instruction':'{"answer": <number>,"unit":"...","reasoning":"..."}'}
        value={'answer':[12,13],'unit':'CNY','reasoning':'Two alternatives'}
        normalized=harness.final_output_value(value,'numeric_or_label',set(value))
        self.assertEqual(normalized['answer'],[12,13])
        self.assertTrue(harness.final_output_errors(normalized,public))

    def test_native_wrapper_preserves_existing_values(self):
        value = {'answer':12,'unit':'CNY','reasoning':'source'}
        for field in ('final_answer','final','response','output'):
            with self.subTest(field=field):
                self.assertEqual(harness.select_object(json.dumps({field:value}),set(value)),value)

    def test_native_double_encoded_json(self):
        value = {'answer':'12','scale':''}
        self.assertEqual(harness.select_object(json.dumps(json.dumps(value)),set(value)),value)

    def test_native_python_literal_is_not_executed(self):
        self.assertEqual(harness.select_object("{'answer':12,'unit':'CNY','reasoning':'source'}",{'answer','unit','reasoning'})['answer'],12)
        self.assertIsNone(harness.select_object("{'answer':__import__('os').system('id'),'scale':''}",{'answer','scale'}))

    def test_trailing_comma_repair_preserves_quote_text(self):
        content = '{"answer":"literal , } and \\\"quoted\\\"", "scale":"",}'
        value = harness.select_object(content,{'answer','scale'})
        self.assertEqual(value['answer'],'literal , } and "quoted"')
        self.assertEqual(value['scale'],'')

    def test_native_guard_unwraps_without_extra_inference(self):
        value={'answer':12,'unit':'CNY','reasoning':'source'}
        public={'instruction':'{"answer": <number>, "unit":"", "reasoning":""}'}
        sdk=FakeSDK([])
        self.assertEqual(harness.guard_final_output({'final_answer':value},{'public':public},sdk),value)
        self.assertEqual(sdk.requests,[])

    def test_financial_numeric_literals_preserve_values(self):
        for source, expected in [('1.25e3',1250),('−0.25',-0.25),('(1,200.50)',-1200.5),('.5',0.5),('0',0)]:
            with self.subTest(source=source):
                self.assertEqual(harness.financial_numeric_literal(source), expected)
        for source in ['Issuer 2024','unknown','1,20','12%','NaN','Infinity','(-12)','1e99']:
            with self.subTest(source=source):
                self.assertIsNone(harness.financial_numeric_literal(source))

    def test_numeric_contract_failure_retains_executed_tool_result(self):
        instruction = 'Return {"answer": <number>, "unit":"...", "reasoning":"..."}'
        original = [{'role':'system','content':instruction},{'role':'user','content':'Source A 10, B 20; total?'}]
        sdk = FakeSDK(['{"expression":"10+20","unit":"CNY","evidence":["A 10, B 20"]}'] + ['{"answer":"unknown","unit":"CNY","reasoning":"Cannot format"}'] * 3)
        observation = {'public':{'instruction':instruction,'question':'What is the total?','tables':[],'text':'A 10, B 20'},'messages':original}
        result = harness.solve(observation, sdk)
        self.assertEqual(result['answer'], 30)
        self.assertEqual(result['unit'], 'CNY')
        self.assertEqual(len(sdk.requests), 4)
        self.assertTrue(any(note.get('tool')=='deterministic_final_renderer' for note in sdk.notes))

    def test_scientific_numeric_answer_normalizes_before_model_repair(self):
        instruction = 'Return {"answer": <number>, "unit":"...", "reasoning":"..."}'
        sdk = FakeSDK(['{"answer":"1.25e3","unit":"CNY","reasoning":"Source literal"}'])
        result = harness.solve({'public':{'instruction':instruction,'question':'Read value'},'messages':[{'role':'system','content':instruction}]},sdk)
        self.assertEqual(result['answer'], 1250)
        self.assertEqual(len(sdk.requests), 1)

    def test_financial_compiler_supports_nested_aliases(self):
        program = harness.financial_expression_program('div(subtract(110,100),100)', {})
        self.assertEqual(harness.execute_program(program, {}), Decimal('0.1'))
        self.assertEqual(program, 'subtract(110, 100), divide(#0, 100)')

    def test_financial_compiler_source_table_default_none(self):
        public = {'tables': {'report': [['Interest incurred', '152.6', '158.1', '167.6']]}}
        for expression in ("table_max('Interest incurred')", "table_max(['Interest incurred'], None)"):
            program = harness.financial_expression_program(expression, public)
            self.assertEqual(program, 'table_max(Interest incurred, none)')
            self.assertEqual(harness.execute_program(program, public), Decimal('167.6'))

    def test_financial_compiler_nested_table_and_arithmetic(self):
        public = {'tables': {'report': [['Interest incurred', '152.6', '158.1', '167.6']]}}
        program = harness.financial_expression_program("divide(table_max('Interest incurred'),const_100)", public)
        self.assertEqual(harness.execute_program(program, public), Decimal('1.676'))

    def test_financial_compiler_sequential_reference_mapping(self):
        program = harness.financial_expression_program('add(1,multiply(2,3)),div(#0,7)', {})
        self.assertEqual(harness.execute_program(program, {}), Decimal(1))

    def test_financial_compiler_minimum_and_absolute_value(self):
        for expression, expected in [('min(110,100)',100),('max(110,100)',110),('abs(-12)',12),('avg([2,4])',3)]:
            with self.subTest(expression=expression):
                self.assertEqual(harness.execute_program(harness.financial_expression_program(expression, {}), {}), Decimal(expected))

    def test_financial_compiler_rejects_code_and_bad_references(self):
        for expression in ['__import__("os").system("id")','open("/etc/passwd")','div(1,0)','pow(2,9999)','divide(#0,7)','add(1,2,3)','table_max("row",12)']:
            with self.subTest(expression=expression):
                with self.assertRaises((ValueError, ArithmeticError, SyntaxError)):
                    harness.financial_expression_program(expression, {})

    def test_complete_json_channel_recovery_only_when_content_missing(self):
        class ChannelSDK(FakeSDK):
            def model(self, messages, max_tokens=None):
                return {'content':'','reasoning_content':'analysis {"expression":"div(110,100)"}', 'error':None}
        sdk = ChannelSDK([])
        response = harness.request(sdk, [{'role':'user','content':'source'}], 'program', 4096)
        self.assertEqual(json.loads(response['content']), {'expression':'div(110,100)'})
        self.assertTrue(any(note.get('tool') == 'complete_json_channel_recovery' for note in sdk.notes))

    def test_prior_native_answer_preserved_without_fabrication(self):
        public = {'instruction':'{"answer": <number>, "unit":"", "reasoning":""}'}
        sdk = FakeSDK([])
        sdk.remaining_tokens = 0
        sdk.calls = [{'content':'{"answer":12,"unit":"CNY","reasoning":"source"}'}]
        result = harness.guard_final_output('unknown', {'public':public,'messages':[]}, sdk)
        self.assertEqual(result['answer'], 12)

    def test_final_guard_preserves_valid_bytes_without_call(self):
        public = {'instruction': 'Return {"answer":"...", "scale":""}'}
        content = '{"answer":"12","scale":"percent"}'
        sdk = FakeSDK([])
        self.assertEqual(harness.guard_final_output(content, {'public': public}, sdk), content)
        self.assertEqual(sdk.requests, [])
        self.assertEqual(sdk.notes, [])

    def test_final_guard_preserves_valid_status(self):
        public = {'instruction': 'status outputs missing_inputs clarification correction evidence'}
        value = {'status': 'AMBIGUOUS', 'outputs': [], 'missing_inputs': [], 'clarification': 'Choose target', 'correction': '', 'evidence': []}
        self.assertEqual(harness.guard_final_output(value, {'public': public}, FakeSDK([])), value)

    def test_final_guard_checks_complete_answerability_types(self):
        public = {'instruction': 'status outputs missing_inputs clarification correction evidence'}
        value = {'status': 'MISSING', 'outputs': [], 'missing_inputs': [{'parameter': 'rate'}], 'clarification': '', 'correction': '', 'evidence': ['source']}
        errors = harness.final_output_errors(value, public)
        self.assertTrue(any('missing_inputs' in error for error in errors))
        self.assertTrue(any('evidence' in error for error in errors))

    def test_final_guard_identical_duplicates_only(self):
        public = {'instruction': 'status outputs missing_inputs clarification correction evidence'}
        output = {'name': 'net_profit', 'value': 12, 'unit': 'CNY'}
        value = {'status': 'ANSWERABLE', 'outputs': [output, copy.deepcopy(output)], 'missing_inputs': [], 'clarification': '', 'correction': '', 'evidence': []}
        kind, required = harness.public_output_contract(public)
        normalized = harness.final_output_value(value, kind, required)
        self.assertEqual(normalized['outputs'], [output])
        value['outputs'][1]['value'] = 13
        normalized = harness.final_output_value(value, kind, required)
        self.assertTrue(harness.final_output_errors(normalized, public))

    def test_final_guard_requires_numeric_only_when_public_contract_says_so(self):
        value = {'answer': 'Issuer Alpha', 'unit': '', 'reasoning': 'Source label'}
        union = {'instruction': '{"answer": ..., "unit":"", "reasoning":""}'}
        numeric = {'instruction': '{"answer": <number>, "unit":"", "reasoning":""}'}
        self.assertEqual(harness.final_output_errors(value, union), [])
        self.assertTrue(harness.final_output_errors(value, numeric))

    def test_final_guard_rejects_nonfinite_and_boolean_answers(self):
        public = {'instruction': '{"answer": <number>, "unit":"", "reasoning":""}'}
        for answer in (float('inf'), float('nan'), True, None):
            with self.subTest(answer=answer):
                self.assertTrue(harness.final_output_errors({'answer': answer, 'unit': '', 'reasoning': ''}, public))

    def test_final_guard_lossless_numeric_format_normalization(self):
        value = {'answer': '1,200.50', 'unit': 'CNY', 'reasoning': 'Exact value'}
        self.assertEqual(harness.final_output_value(value, 'numeric_or_label', set(value))['answer'], 1200.5)
        value['answer'] = 'Issuer 1,200'
        self.assertEqual(harness.final_output_value(value, 'numeric_or_label', set(value))['answer'], 'Issuer 1,200')

    def test_final_guard_program_abstention_not_fabricated_zero(self):
        public = {'instruction': '{"answer":"...", "program":"..."}'}
        value = {'answer': 'unknown', 'program': ''}
        self.assertEqual(harness.guard_final_output(value, {'public': public}, FakeSDK([])), value)

    def test_final_guard_scaled_schema_matches_original_reader(self):
        public = {'instruction': '{"answer":"...", "scale":""}'}
        for answer in ([], [1], None):
            with self.subTest(answer=answer):
                self.assertTrue(harness.final_output_errors({'answer': answer, 'scale': ''}, public))
        self.assertEqual(harness.final_output_errors({'answer': ['Issuer Alpha'], 'scale': ''}, public), [])
        self.assertEqual(harness.final_output_errors({'answer': '', 'scale': ''}, public), [])
        self.assertEqual(harness.final_output_errors({'answer': [''], 'scale': ''}, public), [])

    def test_final_guard_explained_public_contract(self):
        public = {'instruction': '{"answer":"...", "explanation":"..."}'}
        self.assertEqual(harness.public_output_contract(public), ('explained', {'answer', 'explanation'}))
        self.assertTrue(harness.final_output_errors({'answer': '12', 'explanation': []}, public))

    def test_final_guard_repairs_native_protocol_from_original_source(self):
        public = {'instruction': '{"answer":"...", "scale":""}'}
        messages = [{'role': 'system', 'content': public['instruction']}, {'role': 'user', 'content': 'Source amount 12 percent'}]
        sdk = FakeSDK(['{"answer":"12","scale":"percent"}'])
        result = harness.guard_final_output('{"expression":"12"}', {'public': public, 'messages': messages}, sdk)
        self.assertEqual(result, {'answer': '12', 'scale': 'percent'})
        self.assertEqual(sdk.requests[0][:2], messages)
        self.assertEqual(len(sdk.requests), 1)

    def test_final_guard_no_unsupported_success_on_exhaustion(self):
        public = {'instruction': '{"answer": <number>, "unit":"", "reasoning":""}'}
        sdk = FakeSDK([])
        sdk.remaining_tokens = 0
        with self.assertRaisesRegex(ValueError, 'Unresolved public output contract'):
            harness.guard_final_output('unknown', {'public': public, 'messages': []}, sdk)
        self.assertEqual(sdk.requests, [])

    def test_decimal_and_percent(self):
        self.assertEqual(harness.decimal('($1,200.50)'), Decimal('-1200.50'))
        self.assertEqual(harness.decimal('12%'), Decimal('0.12'))
        self.assertEqual(harness.number_text(Decimal('0.000')), '0')
        self.assertEqual(harness.number_text(Decimal('1200')), '1200')

    def test_calculator_precision(self):
        self.assertEqual(harness.calculate('0.1+0.2'), Decimal('0.3'))
        self.assertEqual(harness.calculate('(110-100)/100*100'), Decimal(10))
        self.assertEqual(harness.calculate('sum(1,2,3)+mean(2,4)'), Decimal(9))

    def test_calculator_rejects_code(self):
        for expression in ("__import__('os').system('id')", '(1).__class__', 'open("/etc/passwd")', '2**9999', '1/0', '[1][0]'):
            with self.subTest(expression=expression):
                with self.assertRaises((ValueError, ArithmeticError)):
                    harness.calculate(expression)

    def test_program_arithmetic(self):
        result = harness.execute_program('subtract(110, 100), divide(#0, 100)', {})
        self.assertEqual(result, Decimal('0.1'))
        self.assertEqual(harness.execute_program('multiply(12%, const_100)', {}), Decimal(12))
        self.assertTrue(harness.execute_program('greater(12, 10)', {}))
        self.assertEqual(harness.execute_program('const_m1', {}), Decimal(-1))

    def test_program_row_label(self):
        public = {'tables': {'report': [['Revenue (net)', '1,000', '2,000']]}}
        self.assertEqual(harness.execute_program('table_average(Revenue (net), none)', public), Decimal(1500))

    def test_program_invalid(self):
        for program in ('divide(#0, 10)', 'divide(1, 0)', 'add(1)', '1+2', 'exp(2, 1000)', 'table_sum(missing, none)'):
            with self.subTest(program=program):
                with self.assertRaises((ValueError, ArithmeticError)):
                    harness.execute_program(program, {})

    def test_nested_json_and_last_complete(self):
        raw = 'note {"answer":{"value":3},"unit":"USD","reasoning":"x"}\n{"answer":4,"unit":"USD","reasoning":"y"}'
        self.assertEqual(harness.select_object(raw, {'answer', 'unit', 'reasoning'})['answer'], 4)
        self.assertIsNone(harness.select_object('{"nested":{"answer":4}}', {'answer', 'unit', 'reasoning'}))

    def test_passthrough_text(self):
        observation = {'messages': [{'role': 'system', 'content': 'Return labels separated by commas'}], 'public': {'instruction': 'Return labels separated by commas'}}
        sdk = FakeSDK(['neutral,positive,negative'])
        self.assertEqual(harness.solve(observation, sdk), 'neutral,positive,negative')
        self.assertEqual(sdk.requests[0], observation['messages'])

    def test_preserve_images_and_original(self):
        instruction = 'Return JSON {"answer": ..., "unit":"...", "reasoning":"..."}'
        messages = [{'role': 'system', 'content': instruction}, {'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,abcd'}}, {'type': 'text', 'text': 'read chart'}]}]
        original = copy.deepcopy(messages)
        observation = {'messages': messages, 'public': {'instruction': instruction, 'question': 'Which year?'}}
        sdk = FakeSDK(['{"answer":"2024","unit":"year","reasoning":"read chart"}'])
        self.assertEqual(harness.solve(observation, sdk)['answer'], 2024)
        self.assertEqual(messages, original)
        self.assertEqual(sdk.requests[0][1:len(messages)], original[1:])
        self.assertIn(instruction, sdk.requests[0][0]['content'])

    def test_program_repairs_only_from_tool_error(self):
        instruction = 'Return exactly {"answer":"...", "program":"..."}'
        observation = {'messages': [{'role': 'system', 'content': instruction}], 'public': {'instruction': instruction}}
        sdk = FakeSDK(['{"answer":"0.1","program":"unknown_operation(110,100)"}', '{"answer":"wrong","program":"subtract(110, 100), divide(#0, 100)"}'])
        self.assertEqual(harness.solve(observation, sdk)['answer'], '0.1')
        self.assertEqual(len(sdk.requests), 2)

    def test_no_forced_status_change(self):
        instruction = 'status outputs missing_inputs clarification correction evidence'
        answer = {'status': 'AMBIGUOUS', 'outputs': [], 'missing_inputs': [], 'clarification': 'choose basis', 'correction': '', 'evidence': []}
        sdk = FakeSDK([json.dumps(dict(answer, calculations=[]))])
        observation = {'messages': [{'role': 'system', 'content': instruction}], 'public': {'instruction': instruction}}
        self.assertEqual(harness.solve(observation, sdk), answer)

    def test_schema_repair_preserves_last_response(self):
        instruction = 'Return {"answer":"...","scale":""}'
        sdk = FakeSDK(['{"answer":"12","unit":"percent"}', '{"answer":"12","scale":"percent"}'])
        observation = {'messages': [{'role': 'system', 'content': instruction}], 'public': {'instruction': instruction, 'question': 'extract value'}}
        self.assertEqual(harness.solve(observation, sdk), {'answer': '12', 'scale': 'percent'})

    def test_internal_phase_overrides_only_output_contract(self):
        original = [{'role': 'system', 'content': 'Return only final JSON; no browsing'}, {'role': 'user', 'content': 'Exact source 110 and 100'}]
        messages = harness.planning_messages(original, 'INTERNAL return expression JSON')
        self.assertEqual(messages[1], original[1])
        self.assertIn('no browsing', messages[0]['content'])
        self.assertTrue(messages[0]['content'].endswith('INTERNAL return expression JSON'))
        self.assertEqual(original[0]['content'], 'Return only final JSON; no browsing')

    def test_expression_compiles_to_executable_program(self):
        program = harness.expression_program('(110-100)/100')
        self.assertEqual(harness.execute_program(program, {}), Decimal('0.1'))
        self.assertEqual(harness.execute_program(harness.expression_program('mean(10,20,30)'), {}), Decimal(20))

    def test_table_queries_include_all_selected_pages(self):
        public = {'tables': [[['label', 'weight'], ['A', '2'], ['B', '4']], [['label', 'weight'], ['C', '3']]]}
        tables = harness.report_tables(public)
        value, rows = harness.table_query({'table_ids': [0, 1], 'operation': 'sum_squares', 'column': -1}, tables)
        self.assertEqual((value, rows), (Decimal(29), 3))
        value, rows = harness.table_query({'table_ids': [0, 1], 'operation': 'count', 'filters': [{'column': -1, 'op': 'gt', 'value': '3'}]}, tables)
        self.assertEqual((value, rows), (Decimal(1), 1))

    def test_text_table_rows_not_totals(self):
        padding = 'Narrative\n' * 1200
        text = padding + 'Fund Alpha\nHoldings     Fair value     % of net\nunits       USD            assets\nCompany A   100   200   3.00\nCompany B   200   300   4.00\nTotal investments   300   500   7.00\n'
        table_list = harness.report_tables({'text': text, 'tables': []})
        self.assertEqual(len(table_list), 1)
        self.assertEqual(len(table_list[0]['rows']), 2)
        self.assertEqual(harness.table_query({'table_ids': [0], 'operation': 'sum_squares', 'column': -1}, table_list), (Decimal(25), 2))

    def test_safe_type_and_scale_normalization(self):
        self.assertEqual(harness.normalize_output({'answer': '2024'}, 'numeric_or_label')['answer'], 2024)
        self.assertEqual(harness.normalize_output({'answer': 'Issuer A'}, 'numeric_or_label')['answer'], 'Issuer A')
        self.assertEqual(harness.normalize_output({'answer': '3', 'scale': 'years'}, 'scaled'), {'answer': '3', 'scale': ''})
        self.assertEqual(harness.normalize_output({'answer': '12', 'scale': '%'}, 'scaled')['scale'], 'percent')

    def test_program_plan_uses_compiler(self):
        instruction = 'Return exactly {"answer":"...", "program":"..."}'
        observation = {'messages': [{'role': 'system', 'content': instruction}], 'public': {'instruction': instruction}}
        sdk = FakeSDK(['{"facts":["source 110 and 100"],"expression":"(110-100)/100","explanation":"growth"}'])
        self.assertEqual(harness.solve(observation, sdk)['answer'], '0.1')

    def test_final_stage_has_no_planning_assistant_message(self):
        instruction = 'Return {"answer":0,"unit":"","reasoning":""}'
        observation = {'messages': [{'role': 'system', 'content': instruction}, {'role': 'user', 'content': '110 versus 100'}],
                       'public': {'instruction': instruction, 'question': 'What is the difference?'}}
        sdk = FakeSDK(['{"expression":"110-100","evidence":["110 and 100"],"unit":"USD","table_query":null}',
                       '{"answer":10,"unit":"USD","reasoning":"subtract"}'])
        self.assertEqual(harness.solve(observation, sdk)['answer'], 10)
        self.assertFalse(any(message['role'] == 'assistant' for message in sdk.requests[1]))
        self.assertIn('FINAL ANSWER STAGE', sdk.requests[1][0]['content'])

    def test_executed_result_survives_repeated_format_failure(self):
        instruction = 'Return {"answer":0,"unit":"","reasoning":""}'
        observation = {'messages': [{'role': 'system', 'content': instruction}], 'public': {'instruction': instruction, 'question': 'What is the sum?'}}
        sdk = FakeSDK(['{"expression":"0.1+0.2","evidence":[],"unit":"USD","table_query":null}'] + ['{"expression":"0.3"}'] * 3)
        self.assertEqual(harness.solve(observation, sdk)['answer'], 0.3)
        self.assertTrue(any(note.get('tool') == 'deterministic_final_renderer' for note in sdk.notes))

    def test_numeric_equation_ignores_claimed_result(self):
        program = harness.expression_program('89-94 = 999')
        self.assertEqual(harness.execute_program(program, {}), Decimal(-5))

    def test_assignment_syntax_is_repaired_not_executed(self):
        instruction = 'Return exactly {"answer":"...", "program":"..."}'
        observation = {'messages': [{'role': 'system', 'content': instruction}], 'public': {'instruction': instruction}}
        sdk = FakeSDK(['{"expression":"numerator = 110; result = numerator / 100"}', '{"expression":"110/100"}'])
        self.assertEqual(harness.solve(observation, sdk)['answer'], '1.1')
        self.assertEqual(len(sdk.requests), 2)

    def test_valid_program_fallback_when_expression_is_invalid(self):
        instruction = 'Return exactly {"answer":"...", "program":"..."}'
        observation = {'messages': [{'role': 'system', 'content': instruction}], 'public': {'instruction': instruction}}
        sdk = FakeSDK(['{"expression":"result = 2","program":"add(1, 1)"}'])
        self.assertEqual(harness.solve(observation, sdk)['answer'], '2')

    def test_invalid_program_type_is_repaired(self):
        instruction = 'Return exactly {"answer":"...", "program":"..."}'
        observation = {'messages': [{'role': 'system', 'content': instruction}], 'public': {'instruction': instruction}}
        sdk = FakeSDK(['{"program":["add(1, 1)"]}', '{"program":"add(1, 1)"}'])
        self.assertEqual(harness.solve(observation, sdk)['answer'], '2')

    def test_malformed_table_query_does_not_crash(self):
        instruction = 'Return {"answer":0,"unit":"","reasoning":""}'
        observation = {'messages': [{'role': 'system', 'content': instruction}],
                       'public': {'instruction': instruction, 'question': 'What is the sum?', 'tables': [[['name', 'value'], ['A', '3']]]}}
        sdk = FakeSDK(['{"expression":"","table_query":{"table_ids":[0],"operation":"sum","column":1,"filters":[{"op":"gt"}]}}',
                       '{"answer":3,"unit":"USD","reasoning":"source"}'])
        self.assertEqual(harness.solve(observation, sdk)['answer'], 3)


class SourceBoundTests(unittest.TestCase):
    def calculation(self):
        return {'name': 'net_cash', 'unit': 'million_generic', 'expression': 'assets-debt',
                'inputs': [{'symbol': 'assets', 'value': 72, 'quote': 'Assets are 72 million.'},
                           {'symbol': 'debt', 'value': 11, 'quote': 'Debt is 11 million.'}]}

    def test_source_bound_arithmetic(self):
        ledger, errors = harness.answerability_calculations({'calculations': [self.calculation()]}, 'Assets are 72 million. Debt is 11 million.')
        self.assertFalse(errors)
        self.assertEqual(ledger[0]['result'], '61')
        self.assertTrue(ledger[0]['numeric_bindings_verified'])

    def test_fabricated_quote_is_rejected(self):
        ledger, errors = harness.answerability_calculations({'calculations': [self.calculation()]}, 'No amounts provided.')
        self.assertFalse(ledger)
        self.assertTrue(errors)

    def test_wrong_amount_is_rejected(self):
        calculation = self.calculation()
        calculation['inputs'][0]['value'] = 700
        ledger, errors = harness.answerability_calculations({'calculations': [calculation]}, 'Assets are 72 million. Debt is 11 million.')
        self.assertFalse(ledger)
        self.assertTrue(errors)

    def test_percent_input_normalization(self):
        calculation = {'name': 'rate', 'unit': 'ratio', 'expression': 'rate',
                       'inputs': [{'symbol': 'rate', 'value': 0.07, 'quote': 'The rate is 7%.'}]}
        ledger, errors = harness.answerability_calculations({'calculations': [calculation]}, 'The rate is 7%.')
        self.assertFalse(errors)
        self.assertEqual(ledger[0]['result'], '0.07')

    def test_unbound_symbol_is_rejected(self):
        calculation = self.calculation()
        calculation['expression'] = 'assets-unknown'
        ledger, errors = harness.answerability_calculations({'calculations': [calculation]}, 'Assets are 72 million. Debt is 11 million.')
        self.assertFalse(ledger)
        self.assertTrue(errors)

    def test_duplicate_symbol_is_rejected(self):
        calculation = self.calculation()
        calculation['inputs'].append(copy.deepcopy(calculation['inputs'][0]))
        ledger, errors = harness.answerability_calculations({'calculations': [calculation]}, 'Assets are 72 million. Debt is 11 million.')
        self.assertFalse(ledger)
        self.assertTrue(errors)

    def test_assignment_is_tool_error(self):
        calculation = self.calculation()
        calculation['expression'] = 'assets = 72'
        ledger, errors = harness.answerability_calculations({'calculations': [calculation]}, 'Assets are 72 million. Debt is 11 million.')
        self.assertFalse(ledger)
        self.assertTrue(errors)

    def test_duplicate_target_is_tool_error(self):
        calculation = self.calculation()
        ledger, errors = harness.answerability_calculations({'calculations': [calculation, calculation]}, 'Assets are 72 million. Debt is 11 million.')
        self.assertEqual(len(ledger), 1)
        self.assertEqual(len(errors), 1)

    def test_renderer_never_changes_status(self):
        value = {'status': 'MISSING', 'outputs': []}
        self.assertEqual(harness.render_bound_outputs(value, {'status': 'ANSWERABLE'}, []), value)

    def test_renderer_respects_canonical_unit(self):
        value = {'status': 'ANSWERABLE', 'outputs': [{'name': 'net_cash', 'value': 0, 'unit': 'USD'}]}
        ledger = [{'name': 'net_cash', 'unit': 'million_generic', 'result': '61'}]
        self.assertEqual(harness.render_bound_outputs(value, {'status': 'ANSWERABLE'}, ledger), value)

    def test_renderer_does_not_crash_on_invalid_name(self):
        value = {'status': 'ANSWERABLE', 'outputs': [{'name': [], 'value': 0, 'unit': 'USD'}]}
        self.assertEqual(harness.render_bound_outputs(value, {'status': 'ANSWERABLE'}, []), value)

    def test_renderer_preserves_evidence(self):
        value = {'status': 'ANSWERABLE', 'outputs': [{'name': 'net_cash', 'value': 0, 'unit': 'million_generic'}],
                 'evidence': [{'quote': 'Assets are 72 million.', 'reasoning': 'source'}]}
        ledger = [{'name': 'net_cash', 'unit': 'million_generic', 'result': '61'}]
        rendered = harness.render_bound_outputs(value, {'status': 'ANSWERABLE'}, ledger)
        self.assertEqual(rendered['outputs'][0]['value'], 61)
        self.assertEqual(rendered['evidence'], value['evidence'])
        self.assertEqual(value['outputs'][0]['value'], 0)

    def test_answerability_renders_executed_plan_without_final_model(self):
        instruction = 'status outputs missing_inputs clarification correction evidence'
        source = 'Assets are 72 million. Debt is 11 million.'
        observation = {'messages': [{'role': 'system', 'content': instruction}, {'role': 'user', 'content': source}],
                       'public': {'instruction': instruction, 'question': 'Compute net cash.'}}
        plan = {'status': 'ANSWERABLE', 'calculations': [self.calculation()]}
        sdk = FakeSDK([json.dumps(plan)])
        result = harness.solve(observation, sdk)
        self.assertEqual(result['outputs'][0]['value'], 61)
        self.assertEqual(len(sdk.requests), 1)
        self.assertTrue(any(note.get('tool') == 'decimal_calculator' for note in sdk.notes))


class DecisionAndMessageTests(unittest.TestCase):
    def test_arrays_are_not_confused_with_thousands_separators(self):
        self.assertEqual(harness.quoted_numbers('[91,102,83,124]'), [Decimal(91), Decimal(102), Decimal(83), Decimal(124)])
        self.assertIn(Decimal(1250), harness.quoted_numbers('Cash is 1,250.'))

    def test_literal_expression_is_verified_against_source(self):
        calculation = {'name': 'profit', 'unit': 'USD', 'expression': '(91+102+83+124)/4-95', 'inputs': []}
        entry = harness.bound_calculation(calculation, 'Official fixings are [91,102,83,124]. Strike is 95. Four equal weights apply.')
        self.assertEqual(entry['result'], '5')
        self.assertTrue(entry['source_checked_literals'])

    def test_unknown_literal_is_rejected(self):
        calculation = {'name': 'profit', 'unit': 'USD', 'expression': '93-40', 'inputs': []}
        with self.assertRaises(ValueError):
            harness.bound_calculation(calculation, 'Cash is 40.')

    def test_negative_source_literal_retains_its_sign(self):
        calculation = {'name': 'ratio', 'unit': 'ratio', 'expression': '42/(-14)', 'inputs': []}
        self.assertEqual(harness.bound_calculation(calculation, 'Assets are 42; earnings are -14.')['result'], '-3')

    def test_source_symbol_can_be_reused_consistently(self):
        source = 'Cash is 37.'
        first = {'name': 'cash', 'unit': 'USD', 'expression': 'amount', 'inputs': [{'symbol': 'amount', 'value': 37, 'quote': source}]}
        second = {'name': 'net_cash', 'unit': 'USD', 'expression': 'cash-1', 'inputs': [{'symbol': 'cash', 'value': 37, 'quote': source}]}
        ledger, errors = harness.answerability_calculations({'calculations': [first, second]}, source)
        self.assertFalse(errors)
        self.assertEqual(ledger[1]['result'], '36')

    def test_missing_decision_without_calculations_is_delivered(self):
        instruction = 'status outputs missing_inputs clarification correction evidence'
        source = 'The conversion-date rate is absent.'
        plan = {'status': 'MISSING', 'decision_reason': 'Conversion-date rate is indispensable.', 'missing_inputs': ['conversion-date rate']}
        observation = {'messages': [{'role': 'system', 'content': instruction}, {'role': 'user', 'content': source}],
                       'public': {'instruction': instruction, 'text': source}}
        sdk = FakeSDK([json.dumps(plan)])
        value = harness.solve(observation, sdk)
        self.assertEqual(value['status'], 'MISSING')
        self.assertEqual(value['outputs'], [])
        self.assertEqual(len(sdk.requests), 1)
    def test_input_value_is_read_from_exact_quote(self):
        calculation = {'name': 'cash', 'unit': 'USD', 'expression': 'cash',
                       'inputs': [{'symbol': 'cash', 'quote': 'Cash is 37.'}]}
        entry = harness.bound_calculation(calculation, 'Cash is 37.')
        self.assertEqual(entry['result'], '37')
        self.assertTrue(entry['source_bound_inputs'][0]['auto_read_from_exact_quote'])

    def test_copied_zero_placeholder_is_repaired_from_source(self):
        calculation = {'name': 'rate', 'unit': 'ratio', 'expression': 'rate',
                       'inputs': [{'symbol': 'rate', 'value': 0, 'quote': 'Rate is 11%.'}]}
        entry = harness.bound_calculation(calculation, 'Rate is 11%.')
        self.assertEqual(entry['result'], '0.11')

    def test_ambiguous_quote_is_not_auto_bound(self):
        calculation = {'name': 'cash', 'unit': 'USD', 'expression': 'cash',
                       'inputs': [{'symbol': 'cash', 'quote': 'Cash is 37 and debt is 10.'}]}
        with self.assertRaises(ValueError):
            harness.bound_calculation(calculation, 'Cash is 37 and debt is 10.')

    def test_legitimate_zero_is_preserved(self):
        calculation = {'name': 'fee', 'unit': 'USD', 'expression': 'fee',
                       'inputs': [{'symbol': 'fee', 'value': 0, 'quote': 'The fee is 0.'}]}
        self.assertEqual(harness.bound_calculation(calculation, 'The fee is 0.')['result'], '0')

    def test_missing_input_objects_are_rendered_as_strings(self):
        required = {'status', 'outputs', 'missing_inputs', 'clarification', 'correction', 'evidence'}
        source = 'A conversion rate is not supplied.'
        plan = {'status': 'MISSING', 'missing_inputs': [{'input_name': 'conversion rate'}],
                'evidence': [{'quote': 'paraphrased rate absent', 'reasoning': 'unknown'}]}
        value, errors = harness.render_decision_plan(plan, [], {}, source, required)
        self.assertFalse(errors)
        self.assertTrue(all(isinstance(item, str) for item in value['missing_inputs']))
        self.assertEqual(value['evidence'][0]['quote'], source)

    def test_internal_stage_removes_only_user_final_format(self):
        instruction = 'Status priority. Return exactly one JSON object with outputs.\nA net return ratio is factor-1.\nOutput catalog\n{"net_cash":"USD"}'
        source = '<Related Data> Cash is 30.\n### <User Question> Compute cash.\n### Output Format\n{"answer":0}'
        messages = harness.source_planning_messages([{'role': 'system', 'content': instruction},
                                                    {'role': 'user', 'content': source}], 'Return calculation plan.')
        self.assertNotIn('Return exactly one JSON object', messages[0]['content'])
        self.assertIn('Status priority', messages[0]['content'])
        self.assertIn('A net return ratio is factor-1', messages[0]['content'])
        self.assertIn('Cash is 30.', messages[1]['content'])
        self.assertIn('Compute cash.', messages[1]['content'])
        self.assertNotIn('Output Format', messages[1]['content'])
        self.assertEqual(source.count('Output Format'), 1)

    def test_financial_guidance_is_routed_by_public_case_content(self):
        eps = harness.financial_case_guidance('A statement has preference dividends and EPS.')
        self.assertIn('weighted', eps)
        self.assertNotIn('forward', eps)
        self.assertIn('payment-date', harness.financial_case_guidance('CNY/EUR cash forward'))

    def test_contractual_trigger_and_rounding_execute(self):
        self.assertEqual(harness.contract_calculate('ceil(3.11/0.25)*0.25 if 3.11>1 else 0'), Decimal('3.25'))
        self.assertEqual(harness.contract_calculate('ceil(0.11/0.25)*0.25 if 0.11>1 else 0'), Decimal(0))
        self.assertEqual(harness.contract_calculate('floor(-1.1)'), Decimal(-2))

    def test_number_words_are_source_bound(self):
        calculation = {'name': 'term', 'unit': 'years', 'expression': 'term',
                       'inputs': [{'symbol': 'term', 'value': 2, 'quote': 'exactly two years later'}]}
        self.assertEqual(harness.bound_calculation(calculation, 'It pays exactly two years later.')['result'], '2')

    def test_percent_points_not_silently_reinterpreted(self):
        calculation = {'name': 'rate', 'unit': 'ratio', 'expression': 'rate',
                       'inputs': [{'symbol': 'rate', 'value': 7, 'quote': 'The rate is 7%.'}]}
        with self.assertRaises(ValueError):
            harness.bound_calculation(calculation, 'The rate is 7%.')

    def test_invalid_evidence_is_a_repair_error(self):
        self.assertTrue(harness.answerability_quote_errors({'evidence': None}, 'Source'))

    def test_canonical_catalog_rejects_formula_alias(self):
        required = {'status', 'outputs', 'missing_inputs', 'clarification', 'correction', 'evidence'}
        plan = {'status': 'ANSWERABLE', 'evidence': [{'quote': 'Cash is 30.', 'reasoning': 'amount'}]}
        ledger = [{'name': 'cash_USD_value', 'unit': 'USD', 'result': '30'}]
        unused, errors = harness.render_decision_plan(plan, ledger, {'cash_value': 'USD'}, 'Cash is 30.', required)
        self.assertTrue(any('executed requested numeric outputs' in error for error in errors))

    def test_source_bound_intermediate_dependency_is_executed(self):
        source = 'Capital is 50. Rate is 10%. Term is two years. Manager fraction is 25%.'
        first = {'name': 'preference', 'unit': 'USD', 'expression': 'capital*((1+rate)**term-1)',
                 'inputs': [{'symbol': 'capital', 'value': 50, 'quote': 'Capital is 50.'},
                            {'symbol': 'rate', 'value': 0.1, 'quote': 'Rate is 10%.'},
                            {'symbol': 'term', 'value': 2, 'quote': 'Term is two years.'}]}
        second = {'name': 'carry', 'unit': 'USD', 'expression': 'preference*0.25', 'inputs': []}
        ledger, errors = harness.answerability_calculations({'calculations': [first, second]}, source)
        self.assertFalse(errors)
        self.assertEqual(ledger[1]['result'], '2.625')
        self.assertEqual(ledger[1]['calculation_dependencies'], ['preference'])

    def test_intermediate_unknown_names_are_not_final_outputs(self):
        required = {'status', 'outputs', 'missing_inputs', 'clarification', 'correction', 'evidence'}
        plan = {'status': 'ANSWERABLE', 'evidence': [{'quote': 'Cash is 30.', 'reasoning': 'cash'}]}
        ledger = [{'name': 'intermediate', 'unit': 'USD', 'result': '60'}, {'name': 'cash_value', 'unit': 'USD', 'result': '30'}]
        value, errors = harness.render_decision_plan(plan, ledger, {'cash_value': 'USD'}, 'Cash is 30.', required)
        self.assertFalse(errors)
        self.assertEqual([entry['name'] for entry in value['outputs']], ['cash_value'])

    def test_false_premise_keeps_corrected_numeric_outputs(self):
        required = {'status', 'outputs', 'missing_inputs', 'clarification', 'correction', 'evidence'}
        plan = {'status': 'FALSE_PREMISE', 'correction': 'Cash is 30, not 40.',
                'evidence': [{'quote': 'Cash is 30.', 'reasoning': 'contradiction'}]}
        ledger = [{'name': 'cash_value', 'unit': 'USD', 'result': '30'}]
        value, errors = harness.render_decision_plan(plan, ledger, {'cash_value': 'USD'}, 'Cash is 30.', required)
        self.assertFalse(errors)
        self.assertEqual(value['status'], 'FALSE_PREMISE')
        self.assertEqual(value['outputs'][0]['value'], 30)

    def test_ambiguous_target_keeps_labeled_alternatives(self):
        required = {'status', 'outputs', 'missing_inputs', 'clarification', 'correction', 'evidence'}
        plan = {'status': 'AMBIGUOUS', 'clarification': 'Gross or net?',
                'evidence': [{'quote': 'Gross is 30; net is 25.', 'reasoning': 'two targets'}]}
        ledger = [{'name': 'gross', 'unit': 'USD', 'result': '30'}, {'name': 'net', 'unit': 'USD', 'result': '25'}]
        value, errors = harness.render_decision_plan(plan, ledger, {'gross': 'USD', 'net': 'USD'}, 'Gross is 30; net is 25.', required)
        self.assertFalse(errors)
        self.assertEqual(value['status'], 'AMBIGUOUS')
        self.assertEqual(len(value['outputs']), 2)

    def test_missing_target_does_not_get_fabricated_value(self):
        required = {'status', 'outputs', 'missing_inputs', 'clarification', 'correction', 'evidence'}
        plan = {'status': 'MISSING', 'missing_inputs': ['conversion-date rate'],
                'evidence': [{'quote': 'Cash is EUR 30.', 'reasoning': 'no conversion-date rate supplied'}]}
        value, errors = harness.render_decision_plan(plan, [], {}, 'Cash is EUR 30.', required)
        self.assertFalse(errors)
        self.assertEqual(value['outputs'], [])

    def test_nested_audit_is_rendered_as_native_answer(self):
        source = 'Select wrong statements. Return JSON {"answer": [1]}.'
        observation = {'messages': [{'role': 'user', 'content': source}], 'public': {'messages': []}}
        sdk = FakeSDK(['{"checks":[],"final_answer":{"answer":[2,4]}}'])
        self.assertEqual(harness.solve(observation, sdk), {'answer': [2, 4]})
        self.assertEqual(len(sdk.requests), 1)

    def test_native_answer_type_is_repaired_only_on_error(self):
        source = 'Return JSON {"answer": [1]}.'
        sdk = FakeSDK(['{"final_answer":{"answer":"2"}}', '{"final_answer":{"answer":[2]}}'])
        value = harness.solve_message_task([{'role': 'user', 'content': source}], sdk)
        self.assertEqual(value, {'answer': [2]})
        self.assertEqual(len(sdk.requests), 2)

    def test_message_only_formula_tasks_use_calculator(self):
        source = '<Formula List> Return = final/initial-1. <Related Data> Initial is 50. Final is 60. <User Question> Compute return. Return JSON {"answer": 0}.'
        plan = {'available': True, 'display_unit': 'decimal', 'calculation': {'name': 'answer', 'unit': 'number',
                'expression': 'final/initial-1', 'inputs': [{'symbol': 'final', 'value': 60, 'quote': 'Final is 60.'},
                                                         {'symbol': 'initial', 'value': 50, 'quote': 'Initial is 50.'}]}}
        sdk = FakeSDK([json.dumps(plan)])
        observation = {'messages': [{'role': 'user', 'content': source}], 'public': {'messages': []}}
        self.assertEqual(harness.solve(observation, sdk), {'answer': '0.2'})
        self.assertTrue(any(note.get('tool') == 'source_bound_message_calculator' for note in sdk.notes))

    def test_boxed_predictions_keep_native_two_line_format(self):
        source = 'Return answer_boxed{50.00} and interval_boxed{[45.00,55.00]}.'
        final = 'answer_boxed{40.00}\ninterval_boxed{[36.00,44.00]}'
        sdk = FakeSDK([json.dumps({'final_answer': final})])
        self.assertEqual(harness.solve_message_task([{'role': 'user', 'content': source}], sdk), final)

    def test_dialogue_record_schema_is_preserved(self):
        source = 'Return JSON [{"description_id":1,"answer":[]}].'
        final = [{'description_id': 1, 'answer': ['Dialogue 2']}]
        sdk = FakeSDK([json.dumps({'final_answer': final})])
        result = harness.solve_message_task([{'role': 'user', 'content': source}], sdk)
        self.assertIsInstance(result, str)
        self.assertEqual(json.loads(result), final)


class FinancialReviewTests(unittest.TestCase):
    def test_quote_repair_detects_paraphrase(self):
        value = {'evidence': [{'quote': 'Cash financing 10', 'reasoning': 'source'}]}
        self.assertTrue(harness.answerability_quote_errors(value, 'Cash financing is 10.'))

    def test_exact_quote_is_accepted(self):
        value = {'evidence': [{'quote': 'Cash financing is 10.', 'reasoning': 'source'}]}
        self.assertFalse(harness.answerability_quote_errors(value, 'Cash financing is 10.'))

    def test_program_review_executes_revision(self):
        initial = {'answer': '2', 'program': 'divide(8, 4)'}
        public = {'question': 'Compare the supplied amounts.', 'text': 'Amounts are 8 and 4.'}
        original = [{'role': 'user', 'content': public['text']}]
        sdk = FakeSDK(['{"accepted":false,"expression":"4/8","facts":["Amounts are 8 and 4."]}'])
        result = harness.review_program_result(initial, public, original, sdk)
        self.assertEqual(result['answer'], '0.5')
        self.assertEqual(initial['answer'], '2')

    def test_bad_review_preserves_valid_initial_answer(self):
        initial = {'answer': '2', 'program': 'divide(8, 4)'}
        public = {'question': 'Compare the supplied amounts.', 'text': 'Amounts are 8 and 4.'}
        sdk = FakeSDK(['{"accepted":false,"expression":"result = missing"}'])
        self.assertEqual(harness.review_program_result(initial, public, [], sdk), initial)


class CounterTests(unittest.TestCase):
    def test_source_items_are_counted(self):
        self.assertEqual(harness.count_source_items(['Research', 'Sales', 'Administration']), Decimal(3))

    def test_duplicate_items_are_not_silently_counted(self):
        with self.assertRaises(ValueError):
            harness.count_source_items(['Research', ' research '])

    def test_count_plan_uses_local_tool(self):
        instruction = 'Return {"answer":"...", "scale":""}'
        observation = {'messages': [{'role': 'system', 'content': instruction}, {'role': 'user', 'content': 'Items: Research, Sales, Administration.'}],
                       'public': {'instruction': instruction, 'question': 'How many items are listed?'}}
        sdk = FakeSDK(['{"expression":"","count_items":["Research","Sales","Administration"],"unit":"count"}',
                       '{"answer":"3","scale":""}'])
        result = harness.solve(observation, sdk)
        self.assertEqual(result['answer'], '3')
        self.assertTrue(any(note.get('tool') == 'source_item_counter' for note in sdk.notes))

    def test_final_does_not_receive_planning_template(self):
        instruction = 'Return {"answer":"...", "scale":""}'
        observation = {'messages': [{'role': 'system', 'content': instruction}],
                       'public': {'instruction': instruction, 'question': 'How many items?'}}
        sdk = FakeSDK(['{"expression":"","evidence":["Research","Sales"],"table_query":null}',
                       '{"answer":"2","scale":""}'])
        self.assertEqual(harness.solve(observation, sdk)['answer'], '2')
        self.assertNotIn('"expression"', sdk.requests[1][-1]['content'])
        self.assertNotIn('"table_query"', sdk.requests[1][-1]['content'])


class TypedFinancialToolTests(unittest.TestCase):
    def fixture(self, kind, values):
        entries, lines = {}, []
        for name, value in values.items():
            text = json.dumps(value) if isinstance(value, list) else str(value)
            quote = ('Official certified ' if name == 'fixings' else '') + name + ': ' + text
            lines.append(quote)
            entries[name] = {'value': value, 'quote': quote}
        return {'tool': kind, 'parameters': entries, 'assertions': []}, '\n'.join(lines)

    def execute(self, kind, values):
        plan, source = self.fixture(kind, values)
        result = financial_tools.execute(plan, source, '', harness.quoted_numbers)
        self.assertEqual(result['errors'], [])
        return result

    def waterfall(self, catch_up):
        return self.execute('waterfall', {'capital': 80, 'proceeds': 125, 'preferred_rate': 0.05,
            'years': 3, 'manager_fraction': 0.25, 'accrual': 'compound', 'catch_up': catch_up, 'advisory_fee': 4})

    def test_waterfall_compounded_without_catchup(self):
        result = self.waterfall('none')
        self.assertEqual(Decimal(result['metrics']['manager_carry']['result']), Decimal('8.0975'))
        self.assertEqual(Decimal(result['metrics']['investor_distribution']['result']), Decimal('116.9025'))
        self.assertEqual(Decimal(result['metrics']['manager_total_receipts']['result']), Decimal('12.0975'))

    def test_waterfall_full_catchup(self):
        result = self.waterfall('full')
        self.assertEqual(Decimal(result['metrics']['manager_carry']['result']), Decimal('11.25'))

    def test_waterfall_cash_limited_no_negative_tiers(self):
        result = self.execute('waterfall', {'capital': 80, 'proceeds': 50, 'preferred_rate': 0.05,
            'years': 3, 'manager_fraction': 0.25, 'accrual': 'simple', 'catch_up': 'full'})
        self.assertEqual(Decimal(result['metrics']['manager_carry']['result']), 0)
        self.assertEqual(Decimal(result['metrics']['investor_distribution']['result']), 50)

    def repo(self, call_mode):
        return self.execute('repo', {'bonds': 20, 'face_per_bond': 1000000, 'clean_quote': 98,
            'accrued_quote': 1, 'quote_basis': 100, 'financing': 19, 'annual_rate': 0.08,
            'days': 45, 'day_basis': 360, 'haircut': 0.1, 'trigger': 0.5, 'rounding_quantum': 0.1, 'call_mode': call_mode})

    def test_repo_full_deficit_trigger_is_not_deducted(self):
        result = self.repo('full')
        self.assertEqual(Decimal(result['metrics']['unrounded_full_deficit']['result']), Decimal('1.37'))
        self.assertEqual(Decimal(result['metrics']['cash_margin']['result']), Decimal('1.4'))

    def test_repo_excess_only(self):
        self.assertEqual(Decimal(self.repo('excess')['metrics']['cash_margin']['result']), Decimal('0.9'))

    def fx(self, payment_rate=True):
        values = {'initial_nav': 70, 'initial_cash': 10, 'terminal_securities': 65, 'dividends': 3,
            'opening_fx': 8, 'terminal_fx': 8.2, 'forward_fx': 8.1, 'notional': 25,
            'direction': 'sell', 'dividend_treatment': 'converted_at_payment'}
        if payment_rate:
            values['dividend_fx'] = 8.05
        return self.execute('fx_wealth', values)

    def test_fx_converted_dividend_and_original_idle_cash(self):
        self.assertEqual(Decimal(self.fx()['metrics']['terminal_wealth']['result']), Decimal('636.65'))

    def test_fx_payment_rate_missing_not_replaced_with_terminal_rate(self):
        result = self.fx(False)
        self.assertNotIn('terminal_wealth', result['metrics'])
        self.assertEqual(result['unavailable']['dividend_cny'], ['dividend_fx'])
        self.assertIn('eur_unhedged_return', result['metrics'])

    def derivative(self, activation, barrier):
        return self.execute('barrier_average', {'shares': 400, 'premium': 4000, 'fixings': [72, 100, 120, 108],
            'weights': [1, 1, 1, 1], 'barrier': barrier, 'activation': activation, 'strike': 95, 'conversion': 7})

    def test_derivative_uses_any_fixing_not_mean_for_barrier(self):
        result = self.derivative('any_below', 75)
        self.assertEqual(Decimal(result['metrics']['net_profit']['result']), 10000)

    def test_strict_barrier_and_equality_are_different(self):
        self.assertEqual(Decimal(self.derivative('any_below', 72)['metrics']['net_profit']['result']), -4000)
        self.assertEqual(Decimal(self.derivative('any_at_or_below', 72)['metrics']['net_profit']['result']), 10000)

    def test_quoted_unofficial_observations_rejected(self):
        plan, source = self.fixture('barrier_average', {'fixings': [72, 100]})
        plan['parameters']['fixings']['quote'] = 'Snapshots: [72, 100]'
        result = financial_tools.execute(plan, source + '\nSnapshots: [72, 100]', '', harness.quoted_numbers)
        self.assertNotIn('fixings', {entry['parameter'] for entry in result['bindings']})
        self.assertTrue(result['errors'])

    def eps_fixture(self):
        return self.fixture('eps_monthly', {'profit': 200, 'preference_dividends': 12, 'nonrecurring_gain': 30,
            'opening_shares': 50, 'issued_shares': 12, 'issue_month': 4, 'repurchased_shares': 2,
            'repurchase_month': 10, 'split_factor': 2, 'split_application': 'all_counts'})

    def test_eps_total_earnings_and_weighted_transactions(self):
        plan, source = self.eps_fixture()
        result = financial_tools.execute(plan, source, '', harness.quoted_numbers)
        self.assertEqual(Decimal(result['metrics']['corrected_weighted_shares']['result']), 117)
        self.assertAlmostEqual(float(result['metrics']['basic_eps']['result']), 188 / 117)
        self.assertAlmostEqual(float(result['metrics']['gain_excluded_basic_eps']['result']), 158 / 117)
        self.assertNotIn('diluted_eps', result['metrics'])

    def test_question_assertion_checked_against_source_calculation(self):
        plan, source = self.eps_fixture()
        question = 'Given denominator 126, compute EPS.'
        plan['assertions'] = [{'metric': 'corrected_weighted_shares', 'value': 126, 'quote': 'denominator 126'}]
        result = financial_tools.execute(plan, source, question, harness.quoted_numbers)
        self.assertTrue(result['assertions'][0]['contradicted'])
        plan['assertions'][0].update(value=117, quote='denominator 117')
        result = financial_tools.execute(plan, source, 'Given denominator 117, compute EPS.', harness.quoted_numbers)
        self.assertFalse(result['assertions'][0]['contradicted'])

    def test_source_value_cannot_come_from_question(self):
        plan, source = self.fixture('waterfall', {'capital': 80})
        plan['parameters']['proceeds'] = {'value': 125, 'quote': 'proceeds 125'}
        result = financial_tools.execute(plan, source, 'proceeds 125', harness.quoted_numbers)
        self.assertTrue(any('proceeds' in error for error in result['errors']))

    def test_month_name_and_fractional_percentage_binding(self):
        plan = {'tool': 'eps_monthly', 'parameters': {'issue_month': {'value': 6, 'quote': 'issued on 1 June'}}}
        result = financial_tools.execute(plan, 'issued on 1 June', '', harness.quoted_numbers)
        self.assertEqual(result['errors'], [])
        plan = {'tool': 'waterfall', 'parameters': {'preferred_rate': {'value': 5, 'quote': 'rate is 5%'}}}
        result = financial_tools.execute(plan, 'rate is 5%', '', harness.quoted_numbers)
        self.assertEqual(result['bindings'][0]['value'], '0.05')

    def test_decision_renderer_rejects_invented_premise(self):
        result = self.derivative('any_below', 75)
        decision = {'status': 'FALSE_PREMISE', 'selected_outputs': ['net_profit'], 'missing_inputs': [],
            'clarification': '', 'correction': 'The tool formula was wrong.', 'evidence': []}
        answer, errors = harness.typed_answerability_render(decision, result, {'net_profit': 'CNY'}, 'Report.', 'Compute profit.')
        self.assertTrue(any('actual contradicted assertion' in error for error in errors))
        self.assertEqual(answer['outputs'][0]['value'], 10000)

    def test_typed_agent_executes_then_selects_outputs_without_recalculating(self):
        plan, source = self.fixture('waterfall', {'capital': 80, 'proceeds': 125, 'preferred_rate': 0.05,
            'years': 3, 'manager_fraction': 0.25, 'accrual': 'compound', 'catch_up': 'none'})
        source = 'Distribution waterfall.\n' + source
        instruction = 'status outputs missing_inputs clarification correction evidence\nOutput catalog\n{"manager_carry":"million_generic"}'
        messages = [{'role': 'system', 'content': instruction}, {'role': 'user', 'content': source + '\nQuestion: Compute manager carry.'}]
        observation = {'messages': messages, 'public': {'instruction': instruction, 'text': source, 'question': 'Compute manager carry.'}}
        decision = {'status': 'ANSWERABLE', 'selected_outputs': ['manager_carry'], 'missing_inputs': [],
            'clarification': '', 'correction': '', 'evidence': [{'quote': 'proceeds: 125', 'reasoning': 'Executed proceeds'}]}
        sdk = FakeSDK([json.dumps(plan), json.dumps(decision)])
        result = harness.solve(observation, sdk)
        self.assertEqual(result['outputs'][0]['value'], 8.0975)
        self.assertEqual(len(sdk.requests), 2)
        self.assertIn('execution_steps', sdk.requests[1][-1]['content'])
        self.assertTrue(any(note.get('tool') == 'typed_decision_renderer' for note in sdk.notes))

    def test_plain_parameter_and_separate_quotes_protocol(self):
        plan = {'tool': 'waterfall', 'parameters': {'capital': 80}, 'source_quotes': {'capital': 'capital of 80'}}
        result = financial_tools.execute(plan, 'capital of 80', '', harness.quoted_numbers)
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['bindings'][0]['value'], '80')

    def test_explicit_full_cure_rule_does_not_require_model_to_spell_dsl(self):
        plan = {'tool': 'repo', 'parameters': {'call_mode': 'full'}}
        result = financial_tools.execute(plan, 'A triggered call cures the full collateral deficit.', '', harness.quoted_numbers)
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['bindings'][0]['value'], 'full')

    def test_task_note_overrides_default_catchup(self):
        source = 'The fund allocates 100% to manager until the hurdle is met.\nExecuted task note\nThe amendment removes the catch-up tier.'
        self.assertEqual(financial_tools.resolved_rule('catch_up', source)['value'], 'none')

    def test_unknown_trigger_convention_is_not_invented(self):
        self.assertIsNone(financial_tools.resolved_rule('call_mode', 'The task note controls the full-cure/excess-only convention.'))

    def test_boolean_or_mixed_numeric_array_rejected(self):
        plan, source = self.fixture('barrier_average', {'fixings': [72, 100]})
        plan['parameters']['fixings']['value'] = [72, 100, True]
        result = financial_tools.execute(plan, source, '', harness.quoted_numbers)
        self.assertTrue(result['errors'])

    def test_strike_subtraction_operand_is_not_a_negative_strike(self):
        quote = 'max(weighted average-97,0)'
        plan = {'tool': 'barrier_average', 'parameters': {'strike': {'value': 97, 'quote': quote}}}
        result = financial_tools.execute(plan, quote, '', harness.quoted_numbers)
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['bindings'][0]['value'], '97')

    def test_whitespace_only_quote_difference_returns_actual_source_span(self):
        quote = 'Official fixing certificate [72,100]'
        source = 'Official fixing certificate [72, 100]'
        plan = {'tool': 'barrier_average', 'parameters': {'fixings': {'value': [72, 100], 'quote': quote}}}
        result = financial_tools.execute(plan, source, '', harness.quoted_numbers)
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['bindings'][0]['quote'], source)

    def test_source_quote_list_supported_without_source_values_invented(self):
        source = 'Initial cash financing is 19 million. Round a call upward to 0.1 million.'
        plan = {'tool': 'repo', 'parameters': {'financing': 19, 'rounding_quantum': 0.1},
                'source_quotes': ['Initial cash financing is 19 million.', 'Round a call upward to 0.1 million.']}
        result = financial_tools.execute(plan, source, '', harness.quoted_numbers)
        self.assertEqual(result['errors'], [])
        self.assertEqual({entry['parameter'] for entry in result['bindings']}, {'financing', 'rounding_quantum'})
        plan['parameters']['financing'] = 21
        result = financial_tools.execute(plan, source, '', harness.quoted_numbers)
        self.assertTrue(any('financing' in error for error in result['errors']))

    def test_evidence_extra_metadata_removed_without_changing_quote(self):
        result = self.waterfall('none')
        decision = {'status': 'ANSWERABLE', 'selected_outputs': ['manager_carry'], 'missing_inputs': [],
            'clarification': '', 'correction': '', 'evidence': [{'quote': 'Report.', 'reasoning': 'Source', 'source': 'report'}]}
        answer, errors = harness.typed_answerability_render(decision, result, {'manager_carry': 'million_generic'}, 'Report.', 'Compute carry.')
        self.assertEqual(errors, [])
        self.assertEqual(answer['evidence'], [{'quote': 'Report.', 'reasoning': 'Source'}])

    def test_basic_total_eps_alias_keeps_canonical_basic_metric(self):
        plan, source = self.eps_fixture()
        result = financial_tools.execute(plan, source, '', harness.quoted_numbers)
        decision = {'status': 'ANSWERABLE', 'selected_outputs': ['total_basic_eps'], 'missing_inputs': [],
            'clarification': '', 'correction': '', 'evidence': []}
        answer, errors = harness.typed_answerability_render(decision, result,
            {'total_basic_eps': 'generic_per_share', 'basic_eps': 'generic_per_share'}, source, 'Compute total basic EPS.')
        self.assertEqual(errors, [])
        self.assertEqual({entry['name'] for entry in answer['outputs']}, {'total_basic_eps', 'basic_eps'})

    def test_normalization_does_not_mutate_extraction_plan(self):
        source = 'Initial cash financing is 19 million.'
        plan = {'tool': 'repo', 'parameters': {'financing': 19}, 'source_quotes': [source]}
        before = copy.deepcopy(plan)
        financial_tools.execute(plan, source, '', harness.quoted_numbers)
        self.assertEqual(plan, before)

    def test_reviewer_can_repair_source_parameter_and_reexecute(self):
        plan, source = self.fixture('waterfall', {'capital': 80, 'proceeds': 125, 'preferred_rate': 0.05,
            'years': 3, 'manager_fraction': 0.25, 'accrual': 'compound', 'catch_up': 'none'})
        source = 'Distribution waterfall.\n' + source
        fraction = plan['parameters'].pop('manager_fraction')
        instruction = 'status outputs missing_inputs clarification correction evidence\nOutput catalog\n{"manager_carry":"million_generic"}'
        messages = [{'role': 'system', 'content': instruction}, {'role': 'user', 'content': source + '\nQuestion: Compute manager carry.'}]
        observation = {'messages': messages, 'public': {'instruction': instruction, 'text': source, 'question': 'Compute manager carry.'}}
        decision = {'status': 'ANSWERABLE', 'selected_outputs': ['manager_carry'], 'missing_inputs': [],
            'clarification': '', 'correction': '', 'evidence': []}
        sdk = FakeSDK([json.dumps(plan), json.dumps(plan), json.dumps({'parameter_updates': {'manager_fraction': fraction}}), json.dumps(decision)])
        answer = harness.solve(observation, sdk)
        self.assertEqual(answer['outputs'][0]['value'], 8.0975)
        self.assertEqual(len(sdk.requests), 4)
        self.assertTrue(any(note.get('tool') == 'typed_financial_parameter_repair' for note in sdk.notes))

    def test_explicit_manager_share_read_instead_of_invented_missing_parameter(self):
        source = 'Manager carry is 25% of aggregate profits. Thereafter 30% to manager.'
        plan = {'tool': 'waterfall', 'parameters': {'manager_fraction': None}}
        result = financial_tools.execute(plan, source, '', harness.quoted_numbers)
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['bindings'][0]['value'], '0.3')

    def test_explicit_strike_overrides_zero_copied_from_max_function(self):
        source = 'max(weighted arithmetic average of official fixings-97,0)'
        plan = {'tool': 'barrier_average', 'parameters': {'strike': {'value': 0, 'quote': source}}}
        result = financial_tools.execute(plan, source, '', harness.quoted_numbers)
        self.assertEqual(result['errors'], [])
        self.assertEqual(result['bindings'][0]['value'], '97')

    def test_explicit_transaction_months_and_word_share_counts(self):
        source = 'Twelve shares are issued for cash. Four are repurchased on 1 November.\nCash shares are issued on 1 May.'
        result = financial_tools.execute({'tool': 'eps_monthly', 'parameters': {}}, source, '', harness.quoted_numbers)
        self.assertEqual(result['errors'], [])
        bindings = {entry['parameter']: Decimal(entry['value']) for entry in result['bindings']}
        self.assertEqual(bindings, {'issued_shares': Decimal(12), 'repurchased_shares': Decimal(4),
                                    'issue_month': Decimal(5), 'repurchase_month': Decimal(11)})

    def test_unselected_gross_net_report_target_retains_ambiguity(self):
        result = self.derivative('any_below', 75)
        source = 'Report fields contain CNY cash settlement and CNY net profit after initial premium.'
        result['public_target_selection'] = financial_tools.target_selection('barrier_average', source, 'What is the report amount?')
        decision = {'status': 'ANSWERABLE', 'selected_outputs': ['net_profit'], 'missing_inputs': [],
                    'clarification': '', 'correction': '', 'evidence': []}
        answer, errors = harness.typed_answerability_render(decision, result,
                    {'cash_settlement': 'CNY', 'net_profit': 'CNY'}, source, 'What is the report amount?')
        self.assertEqual(errors, [])
        self.assertEqual(answer['status'], 'AMBIGUOUS')
        self.assertEqual({entry['name'] for entry in answer['outputs']}, {'cash_settlement', 'net_profit'})

    def test_report_target_definition_is_not_an_ambiguous_choice(self):
        source = 'Report amount means net profit after premium.'
        target = financial_tools.target_selection('barrier_average', source, 'What is the report amount?')
        self.assertFalse(target['ambiguous'])
        self.assertEqual(target['targets'], ['net_profit'])

    def test_verified_false_numeric_premise_renders_corrected_outputs(self):
        plan, source = self.eps_fixture()
        question = 'Given the adjusted weighted denominator of 126 million, compute total basic EPS.'
        result = financial_tools.execute(plan, source, question, harness.quoted_numbers)
        self.assertTrue(result['assertions'][0]['contradicted'])
        decision = {'status': 'ANSWERABLE', 'selected_outputs': ['basic_eps'], 'missing_inputs': [],
                    'clarification': '', 'correction': '', 'evidence': []}
        answer, errors = harness.typed_answerability_render(decision, result,
                    {'corrected_weighted_shares': 'million_shares', 'basic_eps': 'generic_per_share'}, source, question)
        self.assertEqual(errors, [])
        self.assertEqual(answer['status'], 'FALSE_PREMISE')
        self.assertEqual({entry['name'] for entry in answer['outputs']}, {'corrected_weighted_shares', 'basic_eps'})

    def test_strict_numeric_comparison_compiles_and_executes(self):
        self.assertTrue(harness.execute_program(harness.expression_program('9000 > 450'), {}))
        self.assertTrue(harness.execute_program(harness.expression_program('40 < 45'), {}))
        self.assertFalse(harness.execute_program(harness.expression_program('40 > 45'), {}))
        self.assertTrue(harness.execute_program(harness.expression_program('(90*100) > (400+50)'), {}))
        with self.assertRaises((ValueError, SyntaxError)):
            harness.expression_program("__import__('os').system('id') > 0")

    def test_shared_scale_list_normalized_without_changing_answer_spans(self):
        value = {'answer': [-1, 2], 'scale': ['percent', 'percentage']}
        normalized = harness.normalize_output(value, 'scaled')
        self.assertEqual(normalized, {'answer': [-1, 2], 'scale': 'percent'})
        self.assertEqual(value['scale'], ['percent', 'percentage'])
        conflict = harness.normalize_output({'answer': [1, 2], 'scale': ['million', 'billion']}, 'scaled')
        self.assertEqual(conflict['scale'], ['million', 'billion'])

    def test_malformed_evidence_json_does_not_erase_valid_decision_fields(self):
        content = '{"status":"ANSWERABLE","selected_outputs":["manager_carry"],"missing_inputs":[],"evidence":[{"quote":"result "manager_carry":8"}]}'
        self.assertEqual(harness.objects(content), [])
        decision = harness.recover_typed_decision(content)
        self.assertEqual(decision['status'], 'ANSWERABLE')
        self.assertEqual(decision['selected_outputs'], ['manager_carry'])
        self.assertEqual(decision['evidence'], [])
        self.assertIsNone(harness.recover_typed_decision('{"status":"ANSWERABLE","outputs":[100000]}'))

    def test_unresolved_program_returns_original_schema_not_planning_json(self):
        instruction = 'Return exactly {"answer":"...","program":"..."}'
        observation = {'messages': [{'role': 'system', 'content': instruction}], 'public': {'instruction': instruction}}
        sdk = FakeSDK(['{"expression":null,"program":null}'] * 3)
        self.assertEqual(harness.solve(observation, sdk), {'answer': 'unknown', 'program': ''})
        self.assertTrue(any(note.get('tool') == 'program_protocol_abstention' for note in sdk.notes))

    def test_official_program_export_removes_python_style_row_quotes(self):
        public = {'tables': [[['performance plans', '12', '17', '15']]]}
        program = harness.canonical_program("table_max('performance plans', none)")
        self.assertEqual(program, 'table_max(performance plans, none)')
        self.assertEqual(harness.execute_program(program, public), 17)
        self.assertEqual(harness.canonical_program("subtract(20, 12), divide('#0', 12)"), 'subtract(20, 12), divide(#0, 12)')

    def test_followup_current_year_level_is_explicit_in_planning_and_review(self):
        instruction = 'Return exactly {"answer":"...","program":"..."}'
        question = 'What was it in 2022?'
        observation = {'messages': [{'role': 'system', 'content': instruction}],
                       'public': {'instruction': instruction, 'question': question}}
        sdk = FakeSDK(['{"expression":"17","program":null}', '{"accepted":true}'])
        result = harness.solve(observation, sdk)
        self.assertEqual(result['answer'], '17')
        self.assertIn(question, sdk.requests[0][-1]['content'])
        self.assertIn('LEVEL', sdk.requests[0][-1]['content'])
        self.assertIn(question, sdk.requests[1][-1]['content'])


if __name__ == '__main__':
    unittest.main()
