import json
import unittest
from decimal import Decimal

import harness
import report_documents
from semantic_tests import GuardSDK


class RepairTests(unittest.TestCase):
    def observation(self, question):
        public = {'instruction': 'Return {"answer":0,"unit":"","reasoning":""}.',
                  'question': question, 'text': '', 'tables': [], 'images': []}
        return {'public': public, 'messages': [{'role': 'system', 'content': public['instruction']},
                                             {'role': 'user', 'content': question}]}

    def test_fraction_is_converted_to_requested_percentage_once(self):
        plan = {'expression': '16/80', 'unit': '%'}
        self.assertEqual(harness.numeric_percent_amount(Decimal('0.2'), plan,
                         'What percentage of revenue came from services?'), Decimal('20'))
        plan['expression'] = '16/80*100'
        self.assertEqual(harness.numeric_percent_amount(Decimal('20'), plan,
                         'What percentage of revenue came from services?'), Decimal('20'))

    def test_percentage_average_is_not_multiplied_again(self):
        plan = {'expression': '(2+4)/2', 'unit': '%'}
        self.assertEqual(harness.numeric_percent_amount(Decimal('3'), plan,
                         'What is the average coupon rate in percent?'), Decimal('3'))

    def test_valid_answer_is_not_overwritten_by_empty_noncount_plan(self):
        sdk = GuardSDK([json.dumps({'expression': '', 'count_items': [], 'unit': 'percent'}),
                        json.dumps({'answer': 20, 'unit': 'percent', 'reasoning': '16/80*100'})])
        result = harness.solve(self.observation('What percentage of revenue came from services?'), sdk)
        self.assertEqual(result['answer'], 20)
        self.assertTrue(any(note.get('tool') == 'planning_operation_validator' for note in sdk.notes))
        self.assertFalse(any(note.get('tool') == 'source_item_counter' for note in sdk.notes))

    def test_numeric_authority_compares_same_percentage_scale(self):
        sdk = GuardSDK([json.dumps({'expression': '16/80', 'unit': '%'}),
                        json.dumps({'answer': 20, 'unit': '%', 'reasoning': '16/80*100'})])
        result = harness.solve(self.observation('What percentage of revenue came from services?'), sdk)
        self.assertEqual(result['answer'], 20)

    def test_indented_right_security_continuations_do_not_shift_pane(self):
        source = '\n'.join(['PORTFOLIO STATEMENT (UNAUDITED)', 'AS AT 31 JULY 2024',
            '                                    Holdings'.ljust(106) + 'Holdings',
            '                                      Fair value'.ljust(110) + 'Fair value',
            'HONG KONG'.ljust(70) + 'HONG KONG',
            'ALPHA BOND 2%'.ljust(70) + 'BETA GOVERNMENT',
            '  10 JULY 2026    100    99    1'.ljust(70) + '  3% 11 JULY 2027    200    198    2',
            'OMEGA BOND 4%'.ljust(70) + 'BETA GOVERNMENT',
            '  12 JULY 2028    300    297    3'.ljust(70) + '  5% 13 JULY 2029    400    396    4',
            'PERFORMANCE RECORD', 'padding ' * 150])
        document = report_documents.parse(source)
        self.assertEqual(len(document['positions']), 4)
        self.assertEqual([row['quantity'] for row in document['positions']],
                         [Decimal(100), Decimal(300), Decimal(200), Decimal(400)])
        self.assertEqual([row['issuer'] for row in document['positions']],
                         ['ALPHA BOND', 'OMEGA BOND', 'BETA GOVERNMENT', 'BETA GOVERNMENT'])

    def test_multiple_security_labels_fail_closed(self):
        source = '\n'.join(['PORTFOLIO STATEMENT (UNAUDITED)', 'AS AT 31 JULY 2024',
            'Holdings    Fair value    Weight', 'ALPHA 2% 10Jul2026 BETA 3% 11Jul2027    100    99    1',
            'PERFORMANCE RECORD', 'padding ' * 150])
        with self.assertRaises(ValueError):
            report_documents.parse(source)

    def test_single_space_quantity_and_annotated_country_heading(self):
        source = '\n'.join(['PORTFOLIO STATEMENT (UNAUDITED)', 'AS AT 30 JUNE 2024',
            'Holdings    Fair value    Weight', 'CHINA (25.05%) (Continued)',
            'ALPHA BOND 2% 10 JULY 2026 100    99    1',
            'BETA BOND 3% 11 JULY 2027 200    198    2',
            'PERFORMANCE RECORD', 'padding ' * 150])
        document = report_documents.parse(source)
        self.assertEqual(len(document['positions']), 2)
        self.assertEqual([row['country'] for row in document['positions']], ['CHINA', 'CHINA'])

    def test_country_adjective_and_year_filter_are_both_applied(self):
        source = '\n'.join(['PORTFOLIO STATEMENT (UNAUDITED)', 'AS AT 30 JUNE 2024',
            'Holdings    Fair value    Weight', 'PHILIPPINES',
            'ALPHA 2% 10Jul2029    100    99    1', 'BETA 3% 11Jul2031    200    198    2',
            'CHINA', 'OMEGA 4% 12Jul2032    300    297    3',
            'PERFORMANCE RECORD', 'padding ' * 150])
        result = report_documents.solve({'text': source,
                         'question': "How many of the Fund's Philippine bonds mature in 2030 or later?"})
        self.assertEqual(result['answer'], 1)

    def test_unknown_country_filter_is_not_silently_ignored(self):
        source = '\n'.join(['PORTFOLIO STATEMENT (UNAUDITED)', 'AS AT 30 JUNE 2024',
            'Holdings    Fair value    Weight', 'CHINA', 'ALPHA 2% 10Jul2031    100    99    1',
            'PERFORMANCE RECORD', 'padding ' * 150])
        self.assertIsNone(report_documents.solve({'text': source,
                          'question': "How many of the Fund's Martian bonds mature in 2030 or later?"}))
