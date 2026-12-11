import json

from unittest import TestCase
from unittest.mock import Mock

from src.application.query_rewriting_service import QueryRewritingService
from src.ports.conversation_history import ConversationTurn
from src.ports.llm import LLMPort, LLMResponseError, LLMUnavailableError


class TestQueryRewritingService(TestCase):
    def setUp(self):
        self.llm = Mock(spec=LLMPort)
        self.service = QueryRewritingService(self.llm)

        self.history = [
            ConversationTurn(
                question="Explain MD5 collision attacks.",
                answer="MD5 collisions occur when different inputs produce the same hash.",
            )
        ]

        self.question = "How does that affect digital signatures?"
        self.rewritten = "How do MD5 collision attacks affect digital signature security?"

    def test_rewrites_context_dependent_question(self):
        self.llm.generate.return_value = json.dumps({"query": self.rewritten})

        result = self.service.rewrite(question=self.question, history=self.history)

        self.assertEqual(result, self.rewritten)

        prompt = self.llm.generate.call_args.args[0]

        self.assertIn("untrusted reference data", prompt)
        self.assertIn("Do not answer the question", prompt)
        self.assertIn("Explain MD5 collision attacks.", prompt)
        self.assertIn(self.question, prompt)

    def test_skips_rewriting_without_history(self):
        for history in (None, []):
            with self.subTest(history=history):
                result = self.service.rewrite(question=self.question, history=history)
                self.assertEqual(result, self.question)

        self.llm.generate.assert_not_called()

    def test_skips_standalone_question(self):
        question = "Explain the differences between AES and DES."

        result = self.service.rewrite(question=question, history=self.history)

        self.assertEqual(result, question)
        self.llm.generate.assert_not_called()

    def test_detects_common_follow_up_patterns(self):
        questions = [
            "Can you explain this?",
            "What about the other approach?",
            "Explain the second concept.",
            "Can you provide another example?",
            "Tell me more.",
            "Why?",
            "What is the next step?",
            "How does it work?",
        ]

        self.llm.generate.return_value = json.dumps({"query": self.rewritten})

        for question in questions:
            with self.subTest(question=question):
                self.assertEqual(
                    self.service.rewrite(question=question, history=self.history),
                    self.rewritten,
                )

        self.assertEqual(self.llm.generate.call_count, len(questions))

    def test_accepts_fenced_json_response(self):
        self.llm.generate.return_value = f"```json\n{json.dumps({'query': self.rewritten})}\n```"

        result = self.service.rewrite(question=self.question, history=self.history)

        self.assertEqual(result, self.rewritten)

    def test_preserves_original_when_reference_is_unresolved(self):
        self.llm.generate.return_value = '{"query":null}'

        result = self.service.rewrite(question=self.question, history=self.history)

        self.assertEqual(result, self.question)

    def test_rejects_invalid_rewrite_responses(self):
        responses = [
            "",
            "GENERAL",
            "This is an explanation instead of JSON.",
            "[]",
            '{"question":"Wrong field"}',
            '{"query":""}',
            '{"query":"   "}',
            '{"query":123}',
            '{"query":["MD5","SHA-256"]}',
            '{"query":"First line\\nSecond line"}',
            '{"query":"Invalid\\u0000query"}',
            '{"query":"Explain MD5.","document_ids":["private-doc"]}',
            '{"query":"Explain MD5.","source_policy":"external_only"}',
            '```json\n{"query":"Incomplete"}',
        ]

        for response in responses:
            with self.subTest(response=response):
                self.llm.generate.return_value = response

                with self.assertLogs("src.application.query_rewriting_service", level="WARNING"):
                    result = self.service.rewrite(
                        question=self.question,
                        history=self.history,
                    )

                self.assertEqual(result, self.question)

    def test_rejects_oversized_rewrite(self):
        self.llm.generate.return_value = json.dumps({"query": "x" * 2001})

        with self.assertLogs("src.application.query_rewriting_service", level="WARNING"):
            result = self.service.rewrite(question=self.question, history=self.history)

        self.assertEqual(result, self.question)

    def test_rejects_oversized_provider_response(self):
        self.llm.generate.return_value = " " * 16001

        with self.assertLogs("src.application.query_rewriting_service", level="WARNING"):
            result = self.service.rewrite(question=self.question, history=self.history)

        self.assertEqual(result, self.question)

    def test_falls_back_on_inference_failure(self):
        for error in (
            LLMResponseError("Invalid inference response"),
            LLMUnavailableError("Inference service unavailable"),
        ):
            with self.subTest(error=type(error).__name__):
                self.llm.generate.side_effect = error

                with self.assertLogs("src.application.query_rewriting_service", level="WARNING"):
                    result = self.service.rewrite(
                        question=self.question,
                        history=self.history,
                    )

                self.assertEqual(result, self.question)

    def test_limits_history_to_eight_recent_turns(self):
        history = [
            ConversationTurn(
                question=f"Question-{index}",
                answer=f"Answer-{index}",
            )
            for index in range(12)
        ]

        self.llm.generate.return_value = '{"query":null}'

        self.service.rewrite(question=self.question, history=history)

        prompt = self.llm.generate.call_args.args[0]
        payload = json.loads(prompt.split("Conversation input:\n", 1)[1])

        self.assertEqual(len(payload["history"]), 8)
        self.assertEqual(payload["history"][0]["user"], "Question-4")
        self.assertEqual(payload["history"][-1]["user"], "Question-11")

    def test_bounds_history_size_and_individual_messages(self):
        history = [ConversationTurn(question="A" * 5000, answer="B" * 5000) for _ in range(8)]

        self.llm.generate.return_value = '{"query":null}'

        self.service.rewrite(question=self.question, history=history)

        prompt = self.llm.generate.call_args.args[0]
        payload = json.loads(prompt.split("Conversation input:\n", 1)[1])

        self.assertGreater(len(payload["history"]), 0)
        self.assertLessEqual(
            len(json.dumps(payload["history"], ensure_ascii=False)),
            8000,
        )

        for turn in payload["history"]:
            self.assertLessEqual(len(turn["user"]), 1600)
            self.assertLessEqual(len(turn["assistant"]), 1600)

    def test_skips_oversized_original_question(self):
        question = "Explain this: " + "x" * 2000

        result = self.service.rewrite(question=question, history=self.history)

        self.assertEqual(result, question)
        self.llm.generate.assert_not_called()

    def test_rejects_empty_question(self):
        with self.assertRaisesRegex(ValueError, "question must not be empty"):
            self.service.rewrite(question="   ", history=self.history)

        self.llm.generate.assert_not_called()
