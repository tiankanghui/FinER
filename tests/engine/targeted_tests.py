import json
import unittest

import harness
import report_portfolios


def sample_report():
    return '\n'.join([
        'INVESTMENT PORTFOLIO (UNAUDITED)', 'Example Equity Fund', 'As at 30 June 2024',
        'Holdings     Fair value   % of net', 'Units          RMB       assets',
        'ALPHA STOCK-A    2    60    3.00',
        'BETA STOCK-A    5    100    5.00',
        'Total investments, at fair value       160     8.00',
        'INVESTMENT PORTFOLIO (UNAUDITED) (CONTINUED)', 'Example Equity Fund (continued)',
        'As at 30 June 2024', 'Holdings     Fair value   % of net', 'Units          RMB       assets',
        'GAMMA STOCK-A    3    120    6.00',
        'STATEMENT OF MOVEMENTS IN INVESTMENT PORTFOLIO (UNAUDITED)', 'Example Equity Fund',
        'For the period ended 30 June 2024', 'Holdings',
        '1 January                  30 June', '2024     Additions    Corporate    Disposals    2024',
        'Units     Units     Action     Units     Units',
        'ALPHA STOCK-A    4    0    -    2    2',
        'BETA STOCK-A    -    5    -    -    5',
        'GAMMA', ' STOCK-A    2    2    -    1    3',
        'SOLD STOCK-A    7    -    -    7    -',
        'END OF TABLE', 'padding ' * 1500,
    ])


class TargetedTests(unittest.TestCase):
    def public(self, suffix):
        return {'question': 'For the Example Equity Fund, ' + suffix, 'text': sample_report()}

    def test_all_continuations_and_strict_threshold(self):
        value = report_portfolios.solve(self.public("how many holdings made up more than 3% of net assets at 30 June 2024, according to the '% of net assets' column?"))
        self.assertEqual(value['answer'], 2)
        self.assertEqual(value['audit']['positions_rows'], 3)

    def test_square_percentage_points_not_fractions(self):
        value = report_portfolios.solve(self.public("using the '% of net assets' column, what is the sum of the squared percentage weights of all its holdings at 30 June 2024?"))
        self.assertEqual(value['answer'], 70)

    def test_opening_zero_join(self):
        value = report_portfolios.solve(self.public('what was the total fair value at 30 June 2024 of the stocks that the fund did not hold on 1 January 2024, in RMB?'))
        self.assertEqual(value['answer'], 100)

    def test_median_all_holdings(self):
        value = report_portfolios.solve(self.public('what was the median fair value of its 3 holdings at 30 June 2024, in RMB?'))
        self.assertEqual(value['answer'], 100)

    def test_expected_count_fails_closed(self):
        self.assertIsNone(report_portfolios.solve(self.public('what was the median fair value of its 4 holdings at 30 June 2024, in RMB?')))

    def test_closed_positions_count_in_disposals(self):
        value = report_portfolios.solve(self.public('how many units in total did the fund dispose of during the period ended 30 June 2024, across all stocks in its statement of movements?'))
        self.assertEqual(value['answer'], 10)
        self.assertEqual(value['audit']['matched_rows'], 4)

    def test_continuing_net_buys(self):
        value = report_portfolios.solve(self.public('among the stocks held both on 1 January 2024 and on 30 June 2024, for how many were the additions during the period larger than the disposals?'))
        self.assertEqual(value['answer'], 1)

    def test_price_per_share_source_operand(self):
        value = report_portfolios.solve(self.public('based on holdings and fair values at 30 June 2024, what was the highest implied price per share among its holdings, in RMB?'))
        self.assertEqual(value['answer'], 40)

    def test_wrong_entity_fails_closed(self):
        public = self.public('what was the median fair value of its 3 holdings at 30 June 2024, in RMB?')
        public['question'] = public['question'].replace('Example Equity Fund', 'Another Fund')
        self.assertIsNone(report_portfolios.solve(public))

    def test_wrong_period_fails_closed(self):
        public = self.public('what was the median fair value of its 3 holdings at 30 June 2023, in RMB?')
        self.assertIsNone(report_portfolios.solve(public))

    def test_no_invented_fx_conversion(self):
        public = self.public('what was the median fair value of its 3 holdings at 30 June 2024, in USD?')
        self.assertIsNone(report_portfolios.solve(public))

    def test_movement_reconciliation_fails_closed(self):
        public = self.public('how many units in total did the fund dispose of during the period ended 30 June 2024, across all stocks in its statement of movements?')
        public['text'] = public['text'].replace('4    0    -    2    2', '4    0    -    2    9')
        self.assertIsNone(report_portfolios.solve(public))

    def test_boxed_audit_envelope_and_spacing(self):
        content = json.dumps({'checks': [], 'final_answer': 'answer_boxed{22.16}\ninterval_boxed{[21.94, 22.38]}'})
        source = 'Use answer_boxed{50.00} and interval_boxed{[47.50,52.50]}; two decimal places.'
        value = harness.render_message_output(content, source)
        self.assertEqual(value, 'answer_boxed{22.16}\ninterval_boxed{[21.94,22.38]}')
        self.assertEqual(harness.message_format_errors(value, 'boxes', source), [])

    def test_sentiment_not_forced_to_price_precision(self):
        source = 'answer_boxed{50.0}\ninterval_boxed{[47.5,52.5]}'
        value = harness.render_message_output('answer_boxed{40.3}\ninterval_boxed{[36.27,44.33]}', source)
        self.assertEqual(value, 'answer_boxed{40.3}\ninterval_boxed{[36.27,44.33]}')
        self.assertEqual(harness.message_format_errors(value, 'boxes', source), [])

    def test_trailing_numeric_json_without_prose(self):
        content = 'A supported calculation follows.\n{"answer": 0.0240}'
        self.assertEqual(harness.render_message_output(content, '{"answer": <numeric result>}'), {'answer': 0.024})

    def test_plain_narrative_with_bracketed_numbers_is_preserved(self):
        content = 'The disclosed items [3, 4] remain unchanged.'
        self.assertEqual(harness.render_message_output(content, 'Return plain narrative text.'), content)

    def test_list_contract_crosses_worker_interface_as_json_string(self):
        class LocalSDK:
            remaining_tokens = 32768

            def model(self, messages, max_tokens=None):
                return {'content': '{"checks":[],"final_answer":[{"description_id":1,"answer":[2]}]}', 'error': None}

            def note(self, value):
                return None

        source = 'Return a JSON list with records {"description_id":1,"answer":[2]}.'
        observation = {'public': {}, 'messages': [{'role': 'user', 'content': source}]}
        result = harness.solve(observation, LocalSDK())
        self.assertIsInstance(result, str)
        self.assertEqual(json.loads(result), [{'description_id': 1, 'answer': [2]}])


if __name__ == '__main__':
    unittest.main()
