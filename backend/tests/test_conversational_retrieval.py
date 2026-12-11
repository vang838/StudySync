import json

from unittest import TestCase
from unittest.mock import Mock

from src.application.assistant_service import AssistantService
from src.application.evidence_relevance_service import EvidenceRelevanceService
from src.application.evidence_retrieval_service import EvidenceRetrievalService
from src.application.rag_service import RAGResult, RAGService
from src.ports.conversation_history import ConversationTurn
from src.ports.course_repository import CourseMetadata, CourseRepositoryPort
from src.ports.llm import LLMPort
from src.schemas.retrieval import Evidence


class TestConversationalRetrieval(TestCase):
    def setUp(self):
        self.llm = Mock(spec=LLMPort)
        self.rag = Mock(spec=RAGService)
        self.rag.generate.return_value = RAGResult(
            answer="Grounded answer.",
            citations=[],
        )

        self.course = CourseMetadata(
            course_id="COMPSCI 469",
            title="Introduction to Computer Security",
            description="Introduction to computer security concepts.",
            subject="COMPSCI",
            professor=None,
            year=2026,
        )

        self.course_repository = Mock(spec=CourseRepositoryPort)
        self.course_repository.get_by_id.return_value = self.course

        self.assistant = AssistantService(
            llm=self.llm,
            rag_service=self.rag,
            course_repository=self.course_repository,
        )

        self.history = [
            ConversationTurn(
                question="Explain MD5 collision attacks.",
                answer="MD5 collisions occur when distinct inputs produce the same hash.",
            )
        ]

        self.question = "How does that affect digital signatures?"
        self.rewritten = "How do MD5 collision attacks affect digital signature security?"

    def test_document_follow_up_preserves_original_question_and_scope(self):
        self.llm.generate.return_value = json.dumps({"query": self.rewritten})

        result = self.assistant.generate(
            question=self.question,
            course_id=self.course.course_id,
            document_ids=["doc-2", "doc-1"],
            hint_level=2,
            history=self.history,
        )

        self.assertEqual(result.mode, "course")
        self.assertEqual(result.answer, "Grounded answer.")

        self.rag.generate.assert_called_once_with(
            question=self.question,
            course_id=self.course.course_id,
            document_ids=["doc-1", "doc-2"],
            hint_level=2,
            source_policy="internal_only",
            retrieval_query=self.rewritten,
        )

        self.llm.generate.assert_called_once()
        self.course_repository.get_by_id.assert_not_called()

    def test_course_follow_up_is_rewritten_before_classification(self):
        self.llm.generate.side_effect = [
            json.dumps({"query": self.rewritten}),
            "COURSE",
        ]

        result = self.assistant.generate(
            question=self.question,
            course_id=self.course.course_id,
            history=self.history,
        )

        self.assertEqual(result.mode, "course")
        self.assertEqual(self.llm.generate.call_count, 2)

        classifier_prompt = self.llm.generate.call_args_list[1].args[0]

        self.assertIn(f"Question: {self.rewritten}", classifier_prompt)

        self.rag.generate.assert_called_once_with(
            question=self.question,
            course_id=self.course.course_id,
            hint_level=None,
            source_policy="internal_only",
            retrieval_query=self.rewritten,
        )

    def test_rewrite_failure_preserves_document_scope(self):
        self.llm.generate.return_value = "Invalid JSON"

        with self.assertLogs("src.application.query_rewriting_service", level="WARNING"):
            result = self.assistant.generate(
                question=self.question,
                course_id=self.course.course_id,
                document_ids=["doc-1"],
                history=self.history,
            )

        self.assertEqual(result.mode, "course")

        self.rag.generate.assert_called_once_with(
            question=self.question,
            course_id=self.course.course_id,
            document_ids=["doc-1"],
            hint_level=None,
            source_policy="internal_only",
            retrieval_query=self.question,
        )

    def test_explicit_external_search_does_not_receive_conversation_context(self):
        question = "Search the web for more details about that."

        result = self.assistant.generate(
            question=question,
            course_id=self.course.course_id,
            history=self.history,
        )

        self.assertEqual(result.mode, "course")

        self.rag.generate.assert_called_once_with(
            question=question,
            course_id=self.course.course_id,
            hint_level=None,
            source_policy="external_only",
            retrieval_query=question,
        )

        self.llm.generate.assert_not_called()

    def test_general_conversation_does_not_invoke_query_rewriting(self):
        self.llm.generate.return_value = "General answer."

        result = self.assistant.generate(
            question=self.question,
            history=self.history,
        )

        self.assertEqual(result.mode, "general")
        self.llm.generate.assert_called_once()
        self.rag.generate.assert_not_called()

        prompt = self.llm.generate.call_args.args[0]

        self.assertIn("Previous conversation", prompt)
        self.assertIn(self.question, prompt)
        self.assertNotIn("Rewrite the current student question", prompt)

    def test_known_course_metadata_question_does_not_invoke_rewriting(self):
        result = self.assistant.generate(
            question="What is this course about?",
            course_id=self.course.course_id,
            history=self.history,
        )

        self.assertEqual(result.mode, "course")
        self.assertIn(self.course.description, result.answer)
        self.llm.generate.assert_not_called()
        self.rag.generate.assert_not_called()

    def test_contextualized_general_question_preserves_original_generation_prompt(self):
        self.llm.generate.side_effect = [
            '{"query":"What is the previously discussed favorite food?"}',
            "GENERAL",
            "Pizza.",
        ]

        history = [
            ConversationTurn(
                question="My favorite food is pizza.",
                answer="Understood.",
            )
        ]

        result = self.assistant.generate(
            question="What was that again?",
            course_id=self.course.course_id,
            history=history,
        )

        self.assertEqual(result.mode, "general")
        self.assertEqual(result.answer, "Pizza.")
        self.assertEqual(self.llm.generate.call_count, 3)
        self.rag.generate.assert_not_called()

        prompt = self.llm.generate.call_args_list[-1].args[0]

        self.assertIn("My favorite food is pizza.", prompt)
        self.assertIn("Current student message:\nWhat was that again?", prompt)

    def test_contextual_query_reaches_retrieval_relevance_and_grounded_generation(self):
        evidence = Evidence(
            evidence_id="internal:md5-chunk",
            text="MD5 collisions can undermine digital signatures based on MD5.",
            quality_score=1.0,
            source={
                "source_type": "internal",
                "metadata": {
                    "document_id": "doc-1",
                    "version_id": "version-1",
                    "chunk_id": "md5-chunk",
                    "course_id": self.course.course_id,
                    "chunk_index": 0,
                },
            },
        )

        retrieval = Mock(spec=EvidenceRetrievalService)
        retrieval.retrieve.return_value = [evidence]

        relevance = Mock(spec=EvidenceRelevanceService)
        relevance.filter.return_value = [evidence]

        rag = RAGService(
            retrieval_service=retrieval,
            llm=self.llm,
            relevance_service=relevance,
        )

        assistant = AssistantService(
            llm=self.llm,
            rag_service=rag,
            course_repository=self.course_repository,
        )

        self.llm.generate.side_effect = [
            json.dumps({"query": self.rewritten}),
            json.dumps(
                {
                    "claims": [
                        {
                            "text": "MD5 collisions can undermine digital signatures based on MD5.",
                            "evidence": [
                                {
                                    "evidence_id": evidence.evidence_id,
                                    "relationship": "supports",
                                    "confidence": 0.95,
                                }
                            ],
                        }
                    ],
                }
            ),
        ]

        result = assistant.generate(
            question=self.question,
            course_id=self.course.course_id,
            document_ids=["doc-1"],
            hint_level=3,
            history=self.history,
        )

        retrieval.retrieve.assert_called_once_with(
            query=self.rewritten,
            course_id=self.course.course_id,
            document_ids=["doc-1"],
            top_k=5,
            source_policy="internal_only",
        )

        relevance.filter.assert_called_once_with(
            question=self.rewritten,
            evidence=[evidence],
        )

        generation_prompt = self.llm.generate.call_args_list[-1].args[0]

        self.assertIn("using only the evidence", generation_prompt)
        self.assertIn("Explain the relevant concepts and reasoning step by step.", generation_prompt)
        self.assertIn(json.dumps(self.question), generation_prompt)
        self.assertIn(json.dumps(self.rewritten), generation_prompt)
        self.assertIn("The contextualized query is not evidence", generation_prompt)

        self.assertEqual(result.evidence_status, "sufficient")
        self.assertEqual(len(result.citations), 1)
        self.assertEqual(result.citations[0].document_id, "doc-1")

    def test_rewritten_query_does_not_enable_ungrounded_fallback(self):
        retrieval = Mock(spec=EvidenceRetrievalService)
        retrieval.retrieve.return_value = []

        rag = RAGService(
            retrieval_service=retrieval,
            llm=self.llm,
        )

        assistant = AssistantService(
            llm=self.llm,
            rag_service=rag,
            course_repository=self.course_repository,
        )

        self.llm.generate.return_value = json.dumps({"query": self.rewritten})

        result = assistant.generate(
            question=self.question,
            course_id=self.course.course_id,
            document_ids=["doc-1"],
            history=self.history,
        )

        self.assertEqual(result.evidence_status, "insufficient")
        self.assertEqual(result.citations, [])
        self.llm.generate.assert_called_once()

        retrieval.retrieve.assert_called_once_with(
            query=self.rewritten,
            course_id=self.course.course_id,
            document_ids=["doc-1"],
            top_k=5,
            source_policy="internal_only",
        )

    def test_unchanged_retrieval_query_preserves_original_analysis_question(self):
        question = "Explain AES encryption."

        self.assertEqual(
            RAGService._build_analysis_question(question, question),
            question,
        )
