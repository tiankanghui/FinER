import unittest

import harness
import quarter_comparisons
from semantic_tests import GuardSDK


class QuarterComparisonTests(unittest.TestCase):
    def policy(self):
        return quarter_comparisons.scope('In how many quarters was ADT in 2025 higher than in the same quarter of 2024 by HK$12 billion or more?')

    def plan(self):
        return {'unit': 'HK$ billion', 'quarters': [
            {'quarter': 'Q1', 'current': 10, 'baseline': 15}, {'quarter': 'Q2', 'current': 30, 'baseline': 18},
            {'quarter': 'Q3', 'current': 31, 'baseline': 20}, {'quarter': 'Q4', 'current': 40, 'baseline': 20}]}

    def test_all_quarters_and_inclusive_threshold(self):
        count, audit = quarter_comparisons.compute(self.plan(), self.policy())
        self.assertEqual(count, 2)
        self.assertEqual(len(audit), 4)
        self.assertTrue(audit[1]['selected'])

    def test_missing_duplicate_or_wrong_unit_fails_closed(self):
        for plan in ({'unit': 'HK$ billion', 'quarters': self.plan()['quarters'][:3]},
                     {'unit': 'HK$ billion', 'quarters': self.plan()['quarters'][:3] + [self.plan()['quarters'][0]]},
                     dict(self.plan(), unit='HK$ million')):
            with self.assertRaises(ValueError):
                quarter_comparisons.compute(plan, self.policy())

    def test_question_without_explicit_cross_year_threshold_is_not_routed(self):
        self.assertIsNone(quarter_comparisons.scope('What is the average of four quarterly numbers?'))
        self.assertIsNone(quarter_comparisons.scope('How many quarters had positive growth?'))

    def test_native_count_comes_from_complete_series_not_model_answer(self):
        import json
        question = 'In how many quarters was ADT in 2025 higher than in the same quarter of 2024 by HK$12 billion or more?'
        public = {'question': question, 'instruction': 'Return {"answer":0,"unit":"","reasoning":""}.', 'text': '', 'tables': []}
        sdk = GuardSDK([json.dumps(self.plan())])
        value = harness.solve({'public': public, 'messages': [{'role': 'user', 'content': question}]}, sdk)
        self.assertEqual(value['answer'], 2)
        self.assertEqual(len(sdk.requests), 1)
