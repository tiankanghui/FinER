import json
import unittest
from decimal import Decimal, localcontext

import format_protocols
import harness
import source_periods
from format_tests import StubSDK
from semantic_tests import GuardSDK


class SourcePeriodTests(unittest.TestCase):
    def report(self):
        return {'text': json.dumps({'post_text': [
            'Research and development expense was $ 12 million , $ 15 million and $ 23 million for the years ended December 31 , 2026 , 2025 and 2024 , respectively .']})}

    def tax_report(self):
        return {'text': json.dumps({'post_text': [
            'Total income tax expense for the years ended December 31 , 2026 , 2025 and 2024 , was different than the amounts of $ 16 million , $ 15 million and $ 6 million , computed by applying the statutory federal rate of 25%.']})}

    def test_explicit_range_includes_middle_year_and_merged_date(self):
        public = dict(self.report(), question='What was total research and development from December 312026 to 2024 in millions?')
        plan = source_periods.range_plan(public)
        self.assertEqual(plan['years'], ['2024', '2025', '2026'])
        self.assertEqual(harness.execute_program(plan['program'], public), Decimal(50))

    def test_range_average_and_explicit_display_unit(self):
        public = dict(self.report(), question='What was average research and development between 2024 and 2026 in thousands?')
        plan = source_periods.range_plan(public)
        self.assertEqual(plan['unit'], 'thousand')
        self.assertEqual(plan['operation'], 'mean')
        with localcontext() as context:
            context.prec = 40
            self.assertEqual(harness.execute_program(plan['program'], public), Decimal(50000) / 3)

    def test_four_year_range_program_references_all_prior_results(self):
        public = {'question': 'What was total research and development from 2023 to 2026?',
                  'text': 'Research and development expense was $ 1 million , $ 2 million , $ 3 million and $ 4 million for the years ended 2026 , 2025 , 2024 and 2023 , respectively.'}
        plan = source_periods.range_plan(public)
        self.assertEqual(plan['program'], 'add(4, 3), add(#0, 2), add(#1, 1)')

    def test_range_cannot_guess_metric_operation_or_missing_year(self):
        for question in ('What portion of total research and development came from 2024 to 2026?',
                         'What was average adjusted research and development from 2024 to 2026?',
                         'What was total sales from 2024 to 2026?',
                         'What was total research and development from 2023 to 2026?',
                         'What was total research and development from 2024 to 2024?',
                         'What was research and development between those three years?'):
            self.assertIsNone(source_periods.range_plan(dict(self.report(), question=question)))

    def test_duplicate_source_series_and_mixed_units_fail_closed(self):
        source = json.loads(self.report()['text'])['post_text'][0]
        for text in (source + '\n' + source, source.replace('$ 23 million', '$ 23 billion')):
            public = {'text': text, 'question': 'What was total research and development from 2024 to 2026?'}
            self.assertIsNone(source_periods.range_plan(public))

    def test_verified_range_cannot_be_overwritten_by_reviewer(self):
        public = dict(self.report(), question='What was total research and development from 2024 to 2026 in millions?',
                      instruction='Return {"answer":"","program":""}.')
        sdk = GuardSDK()
        result = harness.solve({'public': public, 'messages': [{'role': 'user', 'content': public['question']}]}, sdk)
        self.assertEqual(result['answer'], '50')
        self.assertEqual(sdk.requests, [])
        self.assertEqual(sdk.notes[0]['tool'], 'source_aligned_period_calculator')

    def test_review_rejects_other_year_from_ordered_tax_narrative(self):
        public = dict(self.tax_report(), question='What is income before tax in 2025?')
        initial = {'answer': '60', 'program': 'divide(15,0.25)'}
        sdk = GuardSDK(['{"accepted":false,"expression":"6/0.25"}'])
        self.assertEqual(harness.review_program_result(initial, public, [], sdk), initial)
        self.assertIn('another year', str(sdk.notes))

    def test_review_can_correct_other_year_to_requested_year(self):
        public = dict(self.tax_report(), question='What is income before tax in 2025?')
        initial = {'answer': '24', 'program': 'divide(6,0.25)'}
        sdk = GuardSDK(['{"accepted":false,"expression":"15/0.25"}'])
        self.assertEqual(harness.review_program_result(initial, public, [], sdk)['answer'], '60')

    def test_review_keeps_source_display_unit_without_forbidden_conversion(self):
        public = dict(self.tax_report(), question='What is income before tax in 2025?')
        initial = {'answer': '60', 'program': 'divide(15,0.25)'}
        revised = {'answer': '60000000', 'program': 'multiply(15,1000000),divide(#0,0.25)'}
        self.assertTrue(source_periods.revision_errors(initial, revised, public, harness.decimal, harness.program_steps))
        self.assertEqual(source_periods.revision_errors(initial, revised, dict(public, question='What is income before tax in 2025 in dollars?'), harness.decimal, harness.program_steps), [])
        self.assertTrue(source_periods.revision_errors(initial, revised, dict(public, question='What is income before tax in 2025 in thousands?'), harness.decimal, harness.program_steps))

    def test_temporal_variation_uses_end_minus_beginning(self):
        public = {'question': 'What was the variation in net sales from 2024 to 2025?',
                  'tables': [[['', '2025', '2024'], ['net sales', '80', '90']]]}
        sdk = GuardSDK()
        result = harness.enforce_temporal_source_change({'answer': '10', 'program': 'subtract(90,80)'}, public, sdk)
        self.assertEqual(result['answer'], '-10')

    def test_explicit_balance_percentage_is_fraction_not_times_100(self):
        public = {'question': 'How much does that change represent in relation to the beginning balance, in percentage?',
                  'instruction': 'Report rates as fractions, not multiplied by 100.'}
        result = harness.enforce_program_convention({'answer': '700', 'program': 'subtract(16,2),divide(#0,2),multiply(#1,100)'}, public, GuardSDK())
        self.assertEqual(result['answer'], '7')

    def test_cell_instructions_are_sent_only_after_execution_error(self):
        public = {'question': 'What is the difference?', 'instruction': 'Return {"answer":"","program":""}.'}
        sdk = GuardSDK(['{"expression":"bad_name"}', '{"expression":"12-10"}'])
        result = harness.solve_program({'public': public}, sdk, [{'role': 'system', 'content': public['instruction']}], public['instruction'])
        self.assertEqual(result['answer'], '2')
        self.assertNotIn('table_cell', str(sdk.requests[0]))
        self.assertIn('table_cell', str(sdk.requests[1]))


class LabelledCalculationTests(unittest.TestCase):
    def plan(self, expression='source_0/source_1'):
        calculation = {'name': 'answer', 'unit': 'number', 'expression': expression,
                       'inputs': [{'symbol': 'source_0', 'quote': 'Profit is 12.'},
                                  {'symbol': 'source_1', 'quote': 'Equity is 48.'}]}
        return '### INTERNAL PLAN\nAvailable: true\nMissing_inputs: []\nDisplay_unit: decimal\nCalculation: ' + json.dumps(calculation)

    def test_labelled_plan_is_recovered_and_still_source_executed(self):
        source = '### <Formula List>\nratio=profit/equity\n### <Related Data>\nProfit is 12. Equity is 48.\n### <User Question>\nRatio?'
        sdk = StubSDK([self.plan()])
        result = harness.solve_message_calculation([{'role': 'user', 'content': source}], sdk, source)
        self.assertEqual(result, {'answer': '0.25'})
        self.assertEqual(len(sdk.requests), 1)
        self.assertIn('labelled_calculation_plan_recovery', str(sdk.notes))

    def test_recovery_does_not_fabricate_availability_or_calculation(self):
        for text in (self.plan().replace('Available: true', 'Available: false'),
                     self.plan().replace('Available: true', ''),
                     self.plan().replace('Available: true', 'Available: true\nAvailable: false'),
                     self.plan() + '\nCalculation: {}',
                     self.plan().replace('Display_unit: decimal', ''),
                     self.plan().split('Calculation:')[0] + 'Calculation: {"expression":unfinished'):
            self.assertIsNone(format_protocols.calculation_plan(text))

    def test_recovered_unsafe_expression_is_rejected_by_local_tool(self):
        plan = format_protocols.calculation_plan(self.plan('__import__("os").system("echo bad")'))
        with self.assertRaises(ValueError):
            harness.bound_calculation(plan['calculation'], 'Profit is 12. Equity is 48.')

    def test_singleton_record_answer_wraps_without_inventing_an_id(self):
        source = '# Output Format\n[{"description_id":1,"answer":[]}]'
        self.assertEqual(harness.render_message_output('[{"description_id":1,"answer":3}]', source),
                         [{'description_id': 1, 'answer': [3]}])
        for value in (True, -1, 'unknown'):
            result = harness.render_message_output([{'description_id': 1, 'answer': value}], source)
            self.assertEqual(result[0]['answer'], value)

    def test_literal_quote_repair_only_restores_unique_source_formatting(self):
        content = self.plan('source_0').replace('Profit is 12.', '7606387.5')
        source = 'Inventory is 7,606,387.5 dollars. Equity is 48.'
        plan = format_protocols.calculation_plan(content, source)
        self.assertEqual(plan['calculation']['inputs'][0]['quote'], '7,606,387.5')
        self.assertEqual(harness.bound_calculation(plan['calculation'], source)['result'], '7606387.5')
        for source in ('Inventory is 7,606,387.5; another inventory is 7,606,387.5.',
                       'Inventory is 7,606,387.5%.', 'Inventory is (7,606,387.5).'):
            plan = format_protocols.calculation_plan(content, source)
            self.assertEqual(plan['calculation']['inputs'][0]['quote'], '7606387.5')


class StatutoryTaxTests(unittest.TestCase):
    def report(self):
        return {'text': json.dumps({'post_text': [
            'Total income tax expense for the years ended December 31 , 2026 , 2025 and 2024 , was different than the amounts of $ 20 million , $ 7 million and $ 3 million , computed by applying the statutory U.S.',
            'federal income tax rate of 20% (20%) to income before income taxes and minority interest for each of the years.']})}

    def test_year_tax_base_and_percentage_are_source_bound(self):
        public = dict(self.report(), question='What is income before tax in 2025?')
        plan = source_periods.tax_plan(public)
        self.assertEqual(plan['tax_base_amount'], '7')
        self.assertEqual(plan['statutory_tax_rate_fraction'], '0.2')
        self.assertEqual(plan['unit'], 'million')
        self.assertEqual(harness.execute_program(plan['program'], public), Decimal(35))

    def test_explicit_dollar_conversion_keeps_original_year_and_rate(self):
        public = dict(self.report(), question='What is income before tax in 2025 in dollars?')
        self.assertEqual(harness.execute_program(source_periods.tax_plan(public)['program'], public), Decimal(35000000))

    def test_tax_plan_does_not_guess_tax_rate_currency_or_target(self):
        for question in ('What was net income in 2025?', 'What was income before tax in 2025 in CNY?',
                         'What was income before tax in 2023?', 'What was the average income before tax from 2024 to 2025?',
                         'What was adjusted income before tax in 2025?', 'What was income before tax for the overseas division in 2025?'):
            self.assertIsNone(source_periods.tax_plan(dict(self.report(), question=question)))
        for text in (self.report()['text'].replace('tax rate of 20%', 'tax rate of unknown'),
                     self.report()['text'].replace('before income taxes', 'after income taxes'),
                     self.report()['text'].replace('statutory', 'effective'),
                     self.report()['text'].replace('20% (20%)', '20% and another tax rate of 25%')):
            self.assertIsNone(source_periods.tax_plan({'text': text, 'question': 'What is income before tax in 2025?'}))

    def test_verified_tax_plan_needs_no_model_call(self):
        public = dict(self.report(), question='What is income before tax in 2025?', instruction='Return {"answer":"","program":""}.')
        sdk = GuardSDK()
        result = harness.solve({'public': public, 'messages': [{'role': 'user', 'content': public['question']}]}, sdk)
        self.assertEqual(result['answer'], '35')
        self.assertEqual(sdk.requests, [])


if __name__ == '__main__':
    unittest.main()
