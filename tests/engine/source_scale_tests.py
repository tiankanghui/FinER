import json
import unittest

import harness
import source_scales
from semantic_tests import GuardSDK


class SourceScaleTests(unittest.TestCase):
    def public(self, question='What is the average tax expense for 2020 and 2021?'):
        return {'question': question, 'instruction': 'Return {"answer":"","scale":""}.',
                'images': ['synthetic-page'], 'text': '', 'tables': []}

    def plan(self):
        return {'observations': [{'year': '2020', 'value': '1,015', 'unit_source': '€m', 'quote': '2020 tax expense 1,015'},
                                 {'year': '2021', 'value': '1,065', 'unit_source': '€m', 'quote': '2021 tax expense 1,065'}]}

    def test_average_is_executed_with_source_header_scale(self):
        value, audit = source_scales.compute(self.plan(), source_scales.scope(self.public()))
        self.assertEqual(value, {'answer': '1040', 'scale': 'million'})
        self.assertEqual(audit['expression'], '(1015+1065)/2')

    def test_direct_scaled_decrease_is_not_multiplied_twice(self):
        public = self.public('How much did segment expenses decrease by from 2020 to 2021?')
        value, audit = source_scales.compute({'direct_quote': 'Segment expenses decreased $3.6 million from 2020 to 2021.'}, source_scales.scope(public))
        self.assertEqual(value, {'answer': '3.6', 'scale': 'million'})

    def test_mixed_source_scales_are_converted_before_mean(self):
        plan = self.plan()
        plan['observations'][1].update(value='1.065', unit_source='billion', quote='2021 tax expense 1.065')
        value, audit = source_scales.compute(plan, source_scales.scope(self.public()))
        self.assertEqual(value, {'answer': '1040', 'scale': 'million'})

    def test_missing_year_unknown_scale_and_invented_number_are_rejected(self):
        for change in ({'year': '2019'}, {'unit_source': 'unclear header'}, {'value': '999'}):
            plan = self.plan()
            plan['observations'][0].update(change)
            with self.assertRaises(ValueError):
                source_scales.compute(plan, source_scales.scope(self.public()))

    def test_range_mean_includes_all_requested_years(self):
        policy = source_scales.scope(self.public('What was the average tax amount across the 3 year period from 2020 to 2022?'))
        self.assertEqual(policy['years'], ['2020', '2021', '2022'])

    def test_unrelated_or_text_backed_questions_are_not_routed(self):
        for public in (self.public('What is the change in average share units from 2020 to 2021?'),
                       self.public('What was the average exchange rate for 2020 and 2021?'),
                       dict(self.public(), text='source text'), dict(self.public(), images=[])):
            self.assertIsNone(source_scales.scope(public))

    def test_native_solver_returns_tool_value_without_final_model_arithmetic(self):
        public = self.public()
        sdk = GuardSDK([json.dumps(self.plan())])
        value = harness.solve({'public': public, 'messages': [{'role': 'user', 'content': public['question']}]}, sdk)
        self.assertEqual(value, {'answer': '1040', 'scale': 'million'})
        self.assertEqual(len(sdk.requests), 1)

    def test_malformed_thousands_and_boolean_values_are_rejected(self):
        for value in ('1,01', 'sum(1,2)', 'NaN', True):
            with self.assertRaises(ValueError):
                source_scales.parse_number(value)

    def test_accounting_parentheses_keep_the_source_sign(self):
        plan = self.plan()
        plan['observations'][1].update(value='(1,065)', quote='2021 tax expense (1,065)')
        value, audit = source_scales.compute(plan, source_scales.scope(self.public()))
        self.assertEqual(value, {'answer': '-25', 'scale': 'million'})

    def test_direct_decrease_for_other_years_is_rejected(self):
        public = self.public('How much did segment expenses decrease by from 2020 to 2021?')
        with self.assertRaises(ValueError):
            source_scales.compute({'direct_quote': 'Expenses decreased $3.6 million from 2017 to 2018.'}, source_scales.scope(public))

    def test_extraction_stage_supplies_no_example_source_amounts(self):
        public = self.public()
        sdk = GuardSDK([json.dumps(self.plan())])
        harness.solve({'public': public, 'messages': [{'role': 'user', 'content': public['question']}]}, sdk)
        stages = [message['content'] for message in sdk.requests[0]['messages']
                  if isinstance(message.get('content'), str) and 'INTERNAL SOURCE-BOUND YEAR AND SCALE EXTRACTION' in message['content']]
        self.assertEqual(len(stages), 1)
        self.assertNotRegex(stages[0], r'\d')
