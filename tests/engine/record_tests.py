import json
import unittest

import format_protocols
import harness
from format_tests import StubSDK


class TrailingRecordTests(unittest.TestCase):
    def source(self):
        return '# Output Format\n[{"description_id":1,"answer":[]}]'

    def records(self):
        return [{'description_id': 1, 'answer': [2]}, {'description_id': 2, 'answer': []}]

    def test_fenced_list_and_prose_suffix_keep_original_ids(self):
        for prefix in ('```json\n', 'Audit each item.\n\n', '```json\n{"checks":[]}\n\nSupported decisions follow:\n'):
            content = prefix + json.dumps(self.records()) + '\n```'
            self.assertEqual(harness.render_message_output(content, self.source()), self.records())

    def test_last_complete_record_list_is_used_without_merging(self):
        older = [{'description_id': 1, 'answer': [3]}]
        content = json.dumps(older) + '\nCorrection:\n' + json.dumps(self.records())
        self.assertEqual(harness.render_message_output(content, self.source()), self.records())

    def test_explicit_wrapped_answer_retains_existing_priority(self):
        older = [{'description_id': 1, 'answer': [3]}]
        content = json.dumps({'final_answer': older}) + '\n' + json.dumps(self.records())
        self.assertEqual(harness.render_message_output(content, self.source()), older)

    def test_incomplete_record_lists_and_untyped_arrays_are_not_reconstructed(self):
        for content in ('Analysis\n[{"description_id":1,"answer":[],\n{"description_id":2,"answer":[1]}]',
                        'Analysis\n' + json.dumps(self.records())[:-1],
                        'Analysis\n' + json.dumps(self.records()) + '\nFurther analysis',
                        'Analysis\n[{"source_quote":"description_id answer","finding":"not an answer"}]',
                        'Analysis\n[1,2,3]', 'Analysis\n[{"description_id":1,"answer":[],"finding":"extra"}]'):
            self.assertIsNone(format_protocols.record_value(content, self.source()))

    def test_conflicting_explicit_bindings_are_not_overridden(self):
        content = '{"final_answer":[],"final_answer":unfinished}\n' + json.dumps(self.records())
        self.assertIsNone(format_protocols.record_value(content, self.source()))

    def test_renderer_keeps_existing_alias_and_singleton_rules(self):
        content = 'Analysis\n[{"描述编号":"2","answer":3}]'
        self.assertEqual(harness.render_message_output(content, self.source()),
                         [{'description_id': 2, 'answer': [3]}])

    def test_duplicate_ids_still_fail_native_validator(self):
        content = 'Analysis\n[{"description_id":1,"answer":[]},{"description_id":1,"answer":[2]}]'
        value = harness.render_message_output(content, self.source())
        self.assertTrue(harness.message_format_errors(value, 'records', self.source()))

    def test_complete_record_answer_avoids_unnecessary_model_repair(self):
        sdk = StubSDK(['Reasoning\n' + json.dumps(self.records()) + '\n```'])
        value = harness.solve_message_task([{'role': 'user', 'content': self.source()}], sdk)
        self.assertEqual(json.loads(value), self.records())
        self.assertEqual(len(sdk.requests), 1)
        self.assertIn('native_message_output_renderer', str(sdk.notes))


if __name__ == '__main__':
    unittest.main()
