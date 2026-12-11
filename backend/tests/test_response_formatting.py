import json

from unittest import TestCase
from unittest.mock import Mock

from src.application.assistant_service import AssistantService
from src.application.evidence_analysis_service import EvidenceAnalysisService
from src.application.rag_service import RAGService
from src.application.response_formatting import (
    MATHEMATICAL_ACCURACY_INSTRUCTIONS,
    RESPONSE_FORMATTING_INSTRUCTIONS,
)
from src.ports.course_repository import CourseRepositoryPort
from src.ports.llm import LLMPort
from src.schemas.retrieval import Evidence


class TestResponseFormatting(TestCase):
    def setUp(self) -> None:
        self.llm = Mock(spec=LLMPort)
        self.rag_service = Mock(spec=RAGService)
        self.course_repository = Mock(spec=CourseRepositoryPort)
        self.course_repository.get_by_id.return_value = None

        self.service = AssistantService(
            llm=self.llm,
            rag_service=self.rag_service,
            course_repository=self.course_repository,
        )

    def test_general_generation_includes_mathematical_accuracy_guidance(self) -> None:
        self.llm.generate.return_value = "Apply the power rule."

        result = self.service.generate(
            question="Help me integrate x squared.",
            hint_level=1,
        )

        prompt = self.llm.generate.call_args.args[0]

        self.assertIn(RESPONSE_FORMATTING_INSTRUCTIONS, prompt)
        self.assertIn(MATHEMATICAL_ACCURACY_INSTRUCTIONS, prompt)
        self.assertIn("differentiate antiderivatives", prompt)
        self.assertIn("Do not reveal the answer.", prompt)
        self.assertIn("Help me integrate x squared.", prompt)
        self.assertEqual(result.answer, "Apply the power rule.")
        self.assertEqual(result.mode, "general")
        self.llm.generate.assert_called_once()
        self.rag_service.generate.assert_not_called()

    def test_mathematical_guidance_does_not_affect_course_classification(self) -> None:
        answer = r"The derivative is $3x^{2}$."
        self.llm.generate.side_effect = ["GENERAL", answer]

        result = self.service.generate(
            question="Differentiate x cubed.",
            course_id="CS537",
        )

        classifier_prompt = self.llm.generate.call_args_list[0].args[0]
        answer_prompt = self.llm.generate.call_args_list[1].args[0]

        self.assertNotIn(MATHEMATICAL_ACCURACY_INSTRUCTIONS, classifier_prompt)
        self.assertIn(MATHEMATICAL_ACCURACY_INSTRUCTIONS, answer_prompt)
        self.assertEqual(self.llm.generate.call_count, 2)
        self.assertEqual(result.answer, answer)
        self.assertEqual(result.mode, "general")
        self.rag_service.generate.assert_not_called()

    def test_grounded_generation_preserves_mathematical_claim_validation(self) -> None:
        evidence = Evidence(
            evidence_id="external:searxng:calculus",
            text="The derivative of x cubed is three x squared.",
            authority="government_or_education",
            quality_score=1.0,
            source={
                "source_type": "external",
                "provider": "searxng",
                "url": "https://example.edu/calculus",
            },
        )

        answer = r"The derivative is $3x^{2}$."

        self.llm.generate.return_value = json.dumps(
            {
                "claims": [
                    {
                        "text": answer,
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
        )

        service = EvidenceAnalysisService(self.llm)

        result = service.generate(
            question="Differentiate x cubed.",
            evidence=[evidence],
        )

        prompt = self.llm.generate.call_args.args[0]

        self.assertIn(MATHEMATICAL_ACCURACY_INSTRUCTIONS, prompt)
        self.assertIn("Return only valid JSON", prompt)
        self.assertIn("using only the evidence", prompt)
        self.assertIn("do not invent facts", prompt)
        self.assertEqual(result.answer, answer)
        self.assertEqual(result.status, "sufficient")
        self.assertEqual(len(result.claims), 1)
        self.assertEqual(result.claims[0].evidence[0].evidence_id, evidence.evidence_id)
        self.llm.generate.assert_called_once()


if __name__ == "__main__":
    import unittest

    unittest.main()
