import json
import unittest
from decimal import Decimal, localcontext

import dialogue_scope
import harness
import program_protocols
import source_semantics
from semantic_tests import GuardSDK


class ProgramProtocolTests(unittest.TestCase):
    def report(self):
        return {'text': 'Assumed funding trend rates are in the following report table.',
                'tables': [[['', '2025', '2024'], ['ultimate trend rate', '6.75% ( 6.75 % )', '6.25% ( 6.25 % )']]]}

    def test_qualified_three_argument_lookup_uses_actual_source_cells(self):
        public = self.report()
        expression = 'greater(table_cell("assumed funding trend rates","ultimate trend rate","2025"),table_cell("assumed funding trend rates","ultimate trend rate","2024"))'
        program = harness.financial_expression_program(expression, public)
        self.assertEqual(program, 'greater(0.0675, 0.0625)')
        self.assertIs(harness.execute_program(program, public), True)

    def test_named_table_qualifier_disambiguates_matching_row_labels(self):
        public = {'tables': {'domestic': [['', '2025'], ['revenue', '120']],
                             'foreign': [['', '2025'], ['revenue', '240']]}}
        program = harness.financial_expression_program('table_cell("domestic","revenue",2025)', public)
        self.assertEqual(harness.execute_program(program, public), Decimal(120))
        with self.assertRaises(ValueError):
            harness.financial_expression_program('table_cell("missing","revenue",2025)', public)

    def test_qualifier_cannot_override_missing_or_duplicate_source_bindings(self):
        for public in (dict(self.report(), text='Unrelated report.'),
                       dict(self.report(), tables=self.report()['tables'] * 2)):
            with self.assertRaises(ValueError):
                harness.financial_expression_program('table_cell("assumed funding trend rates","ultimate trend rate",2025)', public)
        for expression in ('table_cell(__import__("os"),"ultimate trend rate",2025)',
                           'table_cell("assumed funding trend rates","not a row",2025)',
                           'table_cell("assumed funding trend rates","ultimate trend rate",2026)'):
            with self.assertRaises(ValueError):
                harness.financial_expression_program(expression, self.report())

    def test_named_assignment_dsl_compiles_to_original_sequential_operations(self):
        expression = 'source_a:=table_cell("assumed funding trend rates","ultimate trend rate",2025), source_b:=table_cell("assumed funding trend rates","ultimate trend rate",2024), greater(source_a,source_b)'
        program = harness.financial_expression_program(expression, self.report())
        self.assertEqual(program, 'greater(0.0675, 0.0625)')
        self.assertIs(harness.execute_program(program, self.report()), True)

    def test_assignment_alias_expansion_preserves_exact_decimal_text(self):
        expression = 'first:=12345678901234567890.123456789; second:=first+0.000000001; second-first'
        expanded = program_protocols.assignment_expression(expression)
        self.assertIn('12345678901234567890.123456789', expanded)
        self.assertEqual(harness.execute_program(harness.financial_expression_program(expression, {}), {}), Decimal('0.000000001'))

    def test_assignment_protocol_refuses_forward_unused_and_unsafe_code(self):
        for expression in ('first:=second+1,second:=2,first', 'first:=1,first:=2,first',
                           'first:=1,second:=2,first', 'greater:=1,greater', 'first:=__import__("os"),first',
                           'first:=1,second:=2', 'first:=(1,first', 'first:=1,,first'):
            with self.assertRaises((ValueError, SyntaxError)):
                harness.financial_expression_program(expression, {})

    def test_bounded_repair_accepts_qualified_cell_expression_instead_of_unknown(self):
        public = dict(self.report(), question='Was the ultimate trend rate greater in 2025 than in 2024?')
        sdk = GuardSDK([json.dumps({'expression': 'invalid'}),
                        json.dumps({'expression': 'greater(table_cell("assumed funding trend rates","ultimate trend rate",2025),table_cell("assumed funding trend rates","ultimate trend rate",2024))'})])
        result = harness.solve_program({'public': public}, sdk, [], 'Return {"answer":"","program":""}')
        self.assertEqual(result['answer'], 'yes')
        self.assertEqual(len(sdk.requests), 2)


class DialoguePeriodTests(unittest.TestCase):
    def report(self):
        table = [['balance as of january 1 2023', '20'],
                 ['additions', '25'], ['repairs', '-5'], ['balance as of december 31 2023', '40'],
                 ['additions', '35'], ['repairs', '-5'], ['balance as of december 30 2024', '70'],
                 ['additions', '50'], ['repairs', '-5'], ['balance as of december 28 2025', '115']]
        return {'tables': [table], 'text': json.dumps({'pre_text': ['The balance of reserves for product warranties is shown below.'], 'post_text': []})}

    def observation(self, questions, report=None):
        public = dict(report or self.report(), question=questions[-1], instruction='Return {"answer":"","program":""}. Report percentage ratios as fractions, not multiplied by 100.')
        messages = [{'role': 'user', 'content': 'Financial source\n' + public['text'] + '\n\nQuestion:\n' + questions[0]}]
        for question in questions[1:]:
            messages += [{'role': 'assistant', 'content': '{"answer":"999999","program":"999999"}'},
                         {'role': 'user', 'content': 'Question:\n' + question}]
        return {'public': public, 'messages': messages}

    def scope(self, observation):
        return dialogue_scope.resolve(observation['messages'], observation['public'], harness.tables(observation['public']),
                                      source_semantics.row_matches, source_semantics.normalized)

    def test_implicit_net_change_uses_last_requested_years_not_latest_table_year(self):
        observation = self.observation(['What is the balance of reserve for product warranties in 2024?',
                                        'What about in 2023?', 'What is the net change?'])
        scope = self.scope(observation)
        self.assertEqual(scope['years'], [2023, 2024])
        sdk = GuardSDK()
        result = harness.solve(observation, sdk)
        self.assertEqual(result['answer'], '30')
        self.assertEqual(sdk.requests, [])
        self.assertEqual(observation['public']['question'], 'What is the net change?')

    def test_percentage_recomputes_from_source_and_ignores_bad_previous_answer(self):
        observation = self.observation(['What is the balance of reserve for product warranties in 2024?',
                                        'What about in 2023?', 'What is the net change?',
                                        'What percentage change does this represent?'])
        result = harness.solve(observation, GuardSDK())
        self.assertEqual(result['answer'], '0.75')
        self.assertEqual(result['program'], 'subtract(70, 40), divide(#0, 40)')

    def test_new_named_year_levels_reset_comparison_scope(self):
        questions = ['What is the balance of reserve for product warranties in 2024?', 'What about in 2023?',
                     'What is the net change?', 'What percentage change does this represent?',
                     'What about the balance of reserve for product warranties in 2025?', 'And in 2024?',
                     'What is the net change?', 'What percentage change does this represent?']
        observation = self.observation(questions)
        self.assertEqual(self.scope(observation)['years'], [2024, 2025])
        with localcontext() as context:
            context.prec = 40
            self.assertEqual(harness.solve(observation, GuardSDK())['answer'], str(Decimal(45) / Decimal(70)))

    def test_year_before_is_resolved_once_and_stays_fixed_across_metric_followup(self):
        report = {'text': '', 'tables': [[['', '2025', '2024'], ['index a', '180', '150'], ['index b', '230', '200']]]}
        observation = self.observation(['As of February 21, 2026, what was the total number of shareholders?',
                                       'And in the year before, what was the value of index a?',
                                       'And what was that for index b?'], report)
        scope = self.scope(observation)
        self.assertEqual(scope['question'], 'What was index b in 2025?')
        self.assertEqual(harness.solve(observation, GuardSDK())['answer'], '230')

    def test_explicit_current_year_is_not_rewritten(self):
        observation = self.observation(['What is the balance of reserve for product warranties in 2024?',
                                        'What about in 2023?', 'What about in 2025?'])
        self.assertIsNone(self.scope(observation))

    def test_unrelated_unknown_or_incomplete_scopes_are_not_invented(self):
        cases = [['What was the balance in 2024?', 'What was operating profit?'],
                 ['What was the balance?', 'What is the net change?'],
                 ['What was the balance in 2024?', 'What percentage change does this represent?'],
                 ['What was the balance in 2024?', 'What about in 2023?', 'What was the total number of shareholders?', 'What is the net change?']]
        for questions in cases:
            self.assertIsNone(self.scope(self.observation(questions)))

    def test_future_turns_and_assistant_numbers_cannot_change_resolved_years(self):
        observation = self.observation(['What is the balance of reserve for product warranties in 2024?',
                                        'What about in 2023?', 'What is the net change?'])
        observation['public']['turns'] = [{'question': 'What about in 2025?'}]
        observation['messages'][1]['content'] = 'In 2025 the value was 115.'
        self.assertEqual(self.scope(observation)['years'], [2023, 2024])

    def test_missing_duplicate_or_unrelated_source_balance_fails_closed(self):
        observation = self.observation(['What is the balance of reserve for product warranties in 2024?',
                                        'What about in 2023?', 'What is the net change?'])
        public = observation['public']
        scope = self.scope(observation)
        for changed in (dict(public, text='Unrelated balance report.'),
                        dict(public, tables=public['tables'] * 2),
                        dict(public, tables=[[row for row in public['tables'][0] if '2023' not in str(row[0])]]),
                        dict(public, tables=[public['tables'][0] + [['balance as of december 29 2024', '85']]])):
            self.assertIsNone(dialogue_scope.balance_plan(changed, scope, harness.tables(changed), harness.decimal,
                                                          harness.number_text, source_semantics.normalized))


class DialogueScopeRegressionTests(unittest.TestCase):
    def observation(self, questions, report):
        return DialoguePeriodTests().observation(questions, dict(report, text=report.get('text', '')))

    def scope(self, observation):
        return DialoguePeriodTests().scope(observation)

    def market_report(self):
        return {'text': '', 'tables': [[['', '2025', '2024', '2023'],
                                       ['net sales', '170', '190', '210'],
                                       ['operating profit', '11', '13', '15']]]}

    def relative_questions(self):
        return ['What was the variation in net sales from 2023 to 2024?',
                'And what is this variation as a percentage of those net sales in 2023?',
                'And throughout the subsequent year of this period, what was the change in operating profit?']

    def test_calendar_row_is_never_selected_as_a_financial_metric(self):
        report = {'text': '', 'tables': [[['year', 'pension benefits', 'other benefits'],
                                         ['2024', '10', '20'], ['2025', '15', '25'], ['total', '25', '45']]]}
        value = dialogue_scope.metric('What was expected payment for all benefits in 2024?', harness.tables(report),
                                      source_semantics.row_matches, source_semantics.normalized)
        self.assertEqual(value, 'expected payment for all benefits')

    def test_all_years_and_all_periods_do_not_inherit_single_year_scope(self):
        report = {'text': '', 'tables': [[['year', 'pension benefits', 'other benefits'],
                                         ['2024', '10', '20'], ['2025', '15', '25'], ['total', '25', '45']]]}
        for followup in ('And what was that expected payment for all years?',
                         'What was that for all the periods?', 'What was that for the entire period?'):
            observation = self.observation(['What was expected payment for all benefits in 2024?', followup], report)
            self.assertIsNone(self.scope(observation))

    def test_subsequent_year_uses_previous_comparison_period_not_percentage_base_year(self):
        observation = self.observation(self.relative_questions(), self.market_report())
        scope = self.scope(observation)
        self.assertEqual(scope['metric'], 'operating profit')
        self.assertEqual(scope['years'], [2024, 2025])
        result = harness.solve(observation, GuardSDK())
        self.assertEqual(result, {'answer': '-2', 'program': 'subtract(11, 13)'})

    def test_signed_change_is_carried_into_explicit_base_year_ratio(self):
        observation = self.observation(self.relative_questions() +
                                       ['And how much did this change represent in relation to the 2024 operating profit?'], self.market_report())
        self.assertEqual(self.scope(observation)['years'], [2024, 2025])
        with localcontext() as context:
            context.prec = 40
            self.assertEqual(harness.solve(observation, GuardSDK())['answer'], str(Decimal(-2) / Decimal(13)))

    def test_duplicate_source_change_row_or_year_is_rejected(self):
        observation = self.observation(self.relative_questions(), self.market_report())
        scope = self.scope(observation)
        for report in (dict(self.market_report(), tables=self.market_report()['tables'] * 2),
                       {'tables': [[['', '2025', '2025', '2024'], ['operating profit', '11', '12', '13']]]}):
            self.assertIsNone(dialogue_scope.comparison_plan(report, scope, harness.tables(report), harness.decimal,
                                                             harness.number_text, source_semantics.normalized, source_semantics.selected_column))

    def test_unknown_subsequent_period_is_not_invented(self):
        observation = self.observation(['What was the operating profit?',
                                       'And throughout the subsequent year of this period, what was the change in operating profit?'], self.market_report())
        self.assertIsNone(self.scope(observation))

    def test_arithmetic_reference_recomputes_previous_user_expression_not_first_operand(self):
        report = {'text': '', 'tables': [[['in millions', '2025', '2024'], ['sales', '600', '500']]]}
        observation = self.observation(['What is 3 times 100?', 'What is that divided by 2025 sales?'], report)
        result = harness.solve(observation, GuardSDK())
        self.assertEqual(result, {'answer': '0.5', 'program': 'multiply(3, 100), divide(#0, 600)'})

    def test_arithmetic_reference_rejects_unknown_unsafe_or_zero_sources(self):
        report = {'text': '', 'tables': [[['', '2025'], ['sales', '600']]]}
        for first, second, changed in [('What is revenue times 100?', 'What is that divided by 2025 sales?', report),
                                       ('What is 3 divided by 0?', 'What is that divided by 2025 sales?', report),
                                       ('What is 3 times 100?', 'What is that divided by sales?', report),
                                       ('What is 3 times 100?', 'What is that divided by 2025 sales?', {'tables': report['tables'] * 2}),
                                       ('What is 3 times 100?', 'What is that divided by 2025 sales?', {'tables': [[['', '2025'], ['sales', '0']]]})]:
            observation = self.observation([first, second], changed)
            self.assertIsNone(dialogue_scope.arithmetic_followup(observation['messages'], observation['public'],
                                                               harness.tables(observation['public']), harness.decimal,
                                                               harness.number_text, source_semantics.normalized, source_semantics.selected_column))


if __name__ == '__main__':
    unittest.main()
