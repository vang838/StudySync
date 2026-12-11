import json
import unittest
from unittest.mock import Mock

from src.application.evidence_analysis_service import EvidenceAnalysisService
from src.application.response_formatting import RESPONSE_FORMATTING_INSTRUCTIONS
from src.ports.llm import LLMPort, LLMResponseError
from src.schemas.retrieval import Evidence


class TestEvidenceAnalysisService(unittest.TestCase):
    def setUp(self):
        self.llm = Mock(spec=LLMPort)
        self.service = EvidenceAnalysisService(self.llm)
        self.evidence = [
            Evidence(
                evidence_id="internal:chunk-1",
                text="TCP provides reliable delivery.",
                authority="course_material",
                quality_score=1.0,
                source={
                    "source_type": "internal",
                    "metadata": {
                        "document_id": "doc-1",
                        "version_id": "version-1",
                        "chunk_id": "chunk-1",
                        "course_id": "CS537",
                        "chunk_index": 0,
                    },
                },
            ),
            Evidence(
                evidence_id="external:searxng:reference",
                text="TCP is reliable.",
                authority="government_or_education",
                quality_score=0.9,
                source={
                    "source_type": "external",
                    "provider": "searxng",
                    "url": "https://example.edu/tcp",
                },
            ),
        ]

    def test_detects_agreement_between_independent_sources(self):
        self.llm.generate.return_value = json.dumps(
            {
                "answer": "TCP provides reliable delivery.",
                "claims": [
                    {
                        "text": "TCP provides reliable delivery.",
                        "evidence": [
                            {"evidence_id": "internal:chunk-1", "relationship": "supports", "confidence": 0.95},
                            {
                                "evidence_id": "external:searxng:reference",
                                "relationship": "supports",
                                "confidence": 0.9,
                            },
                        ],
                    }
                ],
            }
        )

        result = self.service.generate(question="What does TCP provide?", evidence=self.evidence)

        self.assertEqual(result.status, "sufficient")
        self.assertTrue(result.claims[0].has_agreement)
        self.assertFalse(result.claims[0].has_conflict)
        self.assertFalse(result.claims[0].is_insufficient)

    def test_excludes_free_form_answer_text_that_is_not_an_assessed_claim(self):
        self.llm.generate.return_value = json.dumps(
            {
                "answer": "TCP provides reliable delivery, and the Moon is made of cheese.",
                "claims": [
                    {
                        "text": "TCP provides reliable delivery.",
                        "evidence": [
                            {"evidence_id": "internal:chunk-1", "relationship": "supports", "confidence": 0.95},
                        ],
                    }
                ],
            }
        )

        result = self.service.generate(question="What does TCP provide?", evidence=self.evidence)

        self.assertEqual(result.status, "sufficient")
        self.assertEqual(result.answer, "TCP provides reliable delivery.")
        self.assertNotIn("Moon", result.answer)

    def test_detects_conflict_without_discarding_stronger_support(self):
        self.llm.generate.return_value = json.dumps(
            {
                "answer": "TCP provides reliable delivery.",
                "claims": [
                    {
                        "text": "TCP provides reliable delivery.",
                        "evidence": [
                            {"evidence_id": "internal:chunk-1", "relationship": "supports", "confidence": 0.95},
                            {
                                "evidence_id": "external:searxng:reference",
                                "relationship": "contradicts",
                                "confidence": 0.8,
                            },
                        ],
                    }
                ],
            }
        )

        result = self.service.generate(question="What does TCP provide?", evidence=self.evidence)

        self.assertEqual(result.status, "conflicting")
        self.assertTrue(result.claims[0].has_conflict)
        self.assertFalse(result.claims[0].is_insufficient)
        self.assertTrue(result.answer.startswith("The available sources disagree"))

    def test_rejects_claim_without_reliable_support(self):
        weak_evidence = self.evidence[1].model_copy(update={"quality_score": 0.4})
        self.llm.generate.return_value = json.dumps(
            {
                "answer": "TCP provides reliable delivery.",
                "claims": [
                    {
                        "text": "TCP provides reliable delivery.",
                        "evidence": [
                            {"evidence_id": weak_evidence.evidence_id, "relationship": "supports", "confidence": 0.95},
                        ],
                    }
                ],
            }
        )

        result = self.service.generate(question="What does TCP provide?", evidence=[weak_evidence])

        self.assertEqual(result.status, "insufficient")
        self.assertTrue(result.claims[0].is_insufficient)
        self.assertIn("enough reliable information", result.answer)

    def test_reports_unresolved_contradiction_as_conflicting(self):
        self.llm.generate.return_value = json.dumps(
            {
                "claims": [
                    {
                        "text": "TCP provides reliable delivery.",
                        "evidence": [
                            {"evidence_id": "internal:chunk-1", "relationship": "supports", "confidence": 0.8},
                            {
                                "evidence_id": "external:searxng:reference",
                                "relationship": "contradicts",
                                "confidence": 1.0,
                            },
                        ],
                    }
                ],
            }
        )

        result = self.service.generate(question="What does TCP provide?", evidence=self.evidence)

        self.assertEqual(result.status, "conflicting")
        self.assertTrue(result.claims[0].has_conflict)
        self.assertTrue(result.claims[0].is_insufficient)
        self.assertIn("couldn't determine a reliable answer", result.answer)

    def test_rejects_invalid_structured_response(self):
        self.llm.generate.return_value = "not json"

        with self.assertRaises(LLMResponseError):
            self.service.generate(question="What does TCP provide?", evidence=self.evidence)

    def test_hint_levels_are_included_in_prompt(self):
        expected_instructions = {
            1: "Give only a brief conceptual hint.",
            2: "Give a stronger hint",
            3: "Explain the relevant concepts",
            4: "Provide deeper guidance",
        }

        for level, instruction in expected_instructions.items():
            with self.subTest(hint_level=level):
                prompt = self.service._build_prompt(
                    question="What does TCP provide?",
                    evidence=self.evidence,
                    hint_level=level,
                )

                self.assertIn(instruction, prompt)
                self.assertIn("What does TCP provide?", prompt)
                self.assertIn("internal:chunk-1", prompt)
                self.assertIn(RESPONSE_FORMATTING_INSTRUCTIONS, prompt)

    def test_formatting_instructions_preserve_json_contract(self):
        prompt = self.service._build_prompt(
            question="Explain the power rule.",
            evidence=self.evidence,
        )

        self.assertIn(RESPONSE_FORMATTING_INSTRUCTIONS, prompt)
        self.assertIn("Apply formatting only inside claim text strings.", prompt)
        self.assertIn("Return only valid JSON", prompt)
        self.assertIn(r"Escape LaTeX backslashes as \\ and line breaks as \n", prompt)
        self.assertIn("Associate only evidence IDs from the input.", prompt)

    def test_preserves_latex_and_markdown_boundaries_between_claims(self):
        evidence = self.evidence[0].model_copy(
            update={
                "text": "The integral of x squared is x cubed divided by three plus C. C is the constant of integration.",
            }
        )
        equation = r"\int x^2\,dx=\frac{x^3}{3}+C"
        first_claim = f"$$\n{equation}\n$$"
        second_claim = "Here, $C$ is the constant of integration."

        association = {
            "evidence_id": evidence.evidence_id,
            "relationship": "supports",
            "confidence": 0.95,
        }

        self.llm.generate.return_value = json.dumps(
            {
                "claims": [
                    {"text": first_claim, "evidence": [association]},
                    {"text": second_claim, "evidence": [association]},
                ],
            }
        )

        result = self.service.generate(
            question="Integrate x squared.",
            evidence=[evidence],
        )

        self.assertEqual(result.status, "sufficient")
        self.assertEqual(result.answer, f"{first_claim}\n\n{second_claim}")
        self.assertEqual(result.claims[0].text, first_claim)
        self.assertEqual(result.claims[1].text, second_claim)
        self.assertEqual(result.claims[0].evidence[0].evidence_id, evidence.evidence_id)
        self.assertEqual(result.claims[1].evidence[0].evidence_id, evidence.evidence_id)


if __name__ == "__main__":
    unittest.main()
