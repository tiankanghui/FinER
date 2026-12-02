import unittest

import enterprise_multiple


def source(value='1200 HKD', earnings='-80 HKD', query='What is the Enterprise Multiple (EV/EBIT) as of December 31, 2024, of ACME?'):
    return ('### <Formula List>\nEnterprise Multiple = \\frac{Enterprise Value (EV)}{Earnings Before Interest and Taxes (EBIT)}\n'
            '### <Related Data>\n|Stock Name|Stock Code|Enterprise Value (EV1) (Trading Date: 2024-12-31)|\n|---|---|---|\n'
            '|ACME|AC.N|' + value + '|\n|OTHER|OT.N|99999 HKD|\n\n'
            '|Stock Name|Stock Code|EBIT (Reporting Period: 2024Annual Report)|\n|---|---|---|\n'
            '|ACME|AC.N|' + earnings + '|\n|OTHER|OT.N|1 HKD|\n### <User Question>\n' + query + '\n### Output Format\n{"answer":0}')


class EnterpriseTests(unittest.TestCase):
    def test_negative_reported_ebit_is_not_replaced_by_another_company(self):
        result = enterprise_multiple.solve(source())
        self.assertEqual(result['answer'], '-15')
        self.assertEqual(len(result['source_inputs']), 2)

    def test_source_money_scales_are_converted_before_division(self):
        self.assertEqual(enterprise_multiple.solve(source('12万元', '1000元'))['answer'], '120')

    def test_cross_currency_ratio_is_not_invented(self):
        self.assertIsNone(enterprise_multiple.solve(source('1200 USD', '-80 HKD')))

    def test_annual_ebit_does_not_replace_a_quarterly_flow(self):
        self.assertIsNone(enterprise_multiple.solve(source().replace('2024Annual Report', '2024Q3')))

    def test_other_trading_date_cannot_replace_requested_year_end(self):
        self.assertIsNone(enterprise_multiple.solve(source().replace('Trading Date: 2024-12-31', 'Trading Date: 2024-12-30')))

    def test_changed_public_formula_is_not_overridden(self):
        self.assertIsNone(enterprise_multiple.solve(source().replace('Taxes (EBIT)', 'Taxes (EBITDA)')))

    def test_counterfactual_remains_on_the_existing_planner(self):
        self.assertIsNone(enterprise_multiple.solve(source(query='Assuming EV doubles, what is the ACME Enterprise Multiple in 2024Annual Report?')))

    def test_zero_denominator_is_not_a_numeric_zero_answer(self):
        self.assertIsNone(enterprise_multiple.solve(source(earnings='0 HKD')))

    def test_unmatched_entity_cannot_borrow_source_cells(self):
        self.assertIsNone(enterprise_multiple.solve(source(query='What is the Enterprise Multiple of ABSENT in 2024Annual Report?')))

