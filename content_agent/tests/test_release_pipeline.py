from unittest.mock import Mock
from types import SimpleNamespace
from django.test import SimpleTestCase
from content_agent.services.final_assessment import FinalAssessment
from content_agent.services.writer import Writer

class ReleasePipelineTests(SimpleTestCase):
    def test_final_assembly_does_not_call_ai(self):
        client = Mock()
        service = FinalAssessment(client=client)
        source = {"provenance": {"job_id": 34}}
        validation = {"passed": True, "checks": {}, "warnings": []}
        result = service.merge_results(source, validation)
        self.assertEqual(result["status"], "assessed")
        self.assertEqual(result["decision"], "ready_for_review")
        self.assertIsNone(result["report"])
        client.chat.assert_not_called()

    def test_missing_required_output_blocks(self):
        result = FinalAssessment.merge_results(
            {"provenance": {"job_id": 34}},
            {"passed": False, "checks": {}, "warnings": []},
        )
        self.assertEqual(result["status"], "blocked")

    def test_writer_rejects_truncated_response_explicitly(self):
        client = Mock()
        response = SimpleNamespace(choices=[SimpleNamespace(
            finish_reason="length", message=SimpleNamespace(content='{"title":')
        )])
        client.chat.return_value = response
        with self.assertRaisesRegex(ValueError, "truncated"):
            Writer(client=client).generate({})
        self.assertEqual(client.chat.call_args.kwargs["timeout"], 180)
        self.assertEqual(client.chat.call_args.kwargs["max_tokens"], 12000)
