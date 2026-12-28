import unittest

import httpx

from app.ollama import ModelOutputError, structured_answer


class OllamaTests(unittest.TestCase):
    def test_reads_only_final_structured_content(self):
        response = httpx.Response(
            200,
            json={"message": {"content": '{"candidates": []}', "thinking": "untrusted thought"}},
            request=httpx.Request("POST", "http://model.test/api/chat"),
        )
        self.assertEqual(structured_answer(response), {"candidates": []})

    def test_code_fence_is_tolerated(self):
        response = httpx.Response(
            200,
            json={"message": {"content": '```json\n{"candidates": []}\n```'}},
            request=httpx.Request("POST", "http://model.test/api/chat"),
        )
        self.assertEqual(structured_answer(response), {"candidates": []})

    def test_empty_thinking_only_response_reports_limit(self):
        response = httpx.Response(
            200,
            json={"done_reason": "length", "message": {"content": "", "thinking": '{"candidates": []}'}},
            request=httpx.Request("POST", "http://model.test/api/chat"),
        )
        with self.assertRaisesRegex(ModelOutputError, "limit generowania"):
            structured_answer(response)

    def test_incomplete_json_reports_limit(self):
        response = httpx.Response(
            200,
            json={"done_reason": "length", "message": {"content": '{"candidates": ['}},
            request=httpx.Request("POST", "http://model.test/api/chat"),
        )
        with self.assertRaisesRegex(ModelOutputError, "limit generowania"):
            structured_answer(response)

    def test_arbitrary_text_rejected(self):
        response = httpx.Response(
            200,
            json={"message": {"content": 'Here is {"candidates": []}'}},
            request=httpx.Request("POST", "http://model.test/api/chat"),
        )
        with self.assertRaises(ModelOutputError):
            structured_answer(response)
