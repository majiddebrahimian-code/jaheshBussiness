import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from content_agent.models import (
    ContentJob, ContentJobRevision, ResearchSource, SourceAccount, SourcePost,
)
from content_agent.services.source_verifier import (
    EvidenceVerificationError, SourceVerifier,
    TemporarySourceError, PermanentSourceError,
)


class SourceVerifierUnitTests(SimpleTestCase):
    def setUp(self):
        self.client = Mock()
        self.verifier = SourceVerifier(client=self.client)
        self.source = {"id": "S1", "title": "Example", "url": "https://example.com/article"}
        self.report = {
            "research_title": "Example topic",
            "key_findings": [{
                "finding": "A useful finding", "evidence": "Supporting context",
                "source_ids": ["S1"],
            }],
            "practical_applications": [],
        }

    def mock_response(self, claims):
        self.client.chat.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(
                content=json.dumps({"claims": claims, "relevant": True, "source_summary": "Relevant source."})
            ))]
        )

    def test_normalize_url(self):
        self.assertEqual(
            self.verifier.normalize_source_url(
                "HTTPS://EXAMPLE.COM/article/?tracking=1#section"
            ),
            "https://example.com/article",
        )

    def test_supported_claim_with_real_quote(self):
        self.mock_response([{
            "claim_id": "key_findings:0", "verdict": "supported",
            "evidence_quote": "Useful evidence exists here.",
            "reason": "The page supports the finding.",
        }])
        result = self.verifier.verify_evidence(
            self.source, self.report, "Useful evidence exists here."
        )
        self.assertEqual(result["claims"][0]["verdict"], "supported")
        self.client.chat.assert_called_once()

    def test_fabricated_quote_does_not_support_claim_but_keeps_relevance(self):
        self.mock_response([{
            "claim_id": "key_findings:0", "verdict": "supported",
            "evidence_quote": "Invented quotation",
            "reason": "Claim is supported.",
        }])
        result = self.verifier.verify_evidence(
            self.source, self.report, "Actual page content."
        )
        self.assertTrue(result["relevant"])
        self.assertEqual(result["claims"][0]["verdict"], "unclear")
        self.assertEqual(result["claims"][0]["evidence_quote"], "")

    def test_unsupported_claim_can_have_empty_quote(self):
        self.mock_response([{
            "claim_id": "key_findings:0", "verdict": "unsupported",
            "evidence_quote": "", "reason": "No supporting evidence.",
        }])
        result = self.verifier.verify_evidence(
            self.source, self.report, "Actual page content."
        )
        self.assertEqual(result["claims"][0]["verdict"], "unsupported")

    def test_http_timeout_is_temporary(self):
        session = Mock()
        session.__enter__ = Mock(return_value=session)
        session.__exit__ = Mock(return_value=False)
        session.get.side_effect = requests.Timeout("timeout")
        with patch("content_agent.services.source_verifier.requests.Session",
                   return_value=session), patch.object(self.verifier, "validate_url"):
            with self.assertRaises(TemporarySourceError):
                self.verifier.fetch_page(self.source["url"])


    def test_conceptual_support_does_not_require_identical_sentence(self):
        self.mock_response([{
            "claim_id": "key_findings:0", "verdict": "supported",
            "evidence_quote": "", "reason": "The source supports the same concept.",
        }])
        result = self.verifier.verify_evidence(
            self.source, self.report, "Open questions encourage discussion."
        )
        self.assertEqual(result["claims"][0]["verdict"], "supported")
        prompt = self.client.chat.call_args.kwargs["messages"][0]["content"]
        self.assertIn("not word-for-word similarity", prompt)

    def test_numeric_claim_without_quote_is_not_verified(self):
        self.report["key_findings"][0]["finding"] = "Sales increased by 40 percent."
        self.mock_response([{
            "claim_id": "key_findings:0", "verdict": "supported",
            "evidence_quote": "", "reason": "The source supports the concept.",
        }])
        result = self.verifier.verify_evidence(
            self.source, self.report, "The source discusses sales growth."
        )
        self.assertEqual(result["claims"][0]["verdict"], "unclear")


class SourceVerifierJobTests(TestCase):
    def setUp(self):
        account = SourceAccount.objects.create(username="verifiertest")
        post = SourcePost.objects.create(
            account=account, external_id="verifier-test-post",
            content="Test post", url="https://example.com/post",
            published_at=timezone.now(),
        )
        self.job = ContentJob.objects.create(
            source_post=post, current_stage=ContentJob.Stage.VERIFYING_SOURCES,
        )
        self.report = {
            "research_title": "Test topic",
            "key_findings": [{
                "finding": "Finding one", "evidence": "Context one",
                "source_ids": ["S1"],
            }, {
                "finding": "Finding two", "evidence": "Context two",
                "source_ids": ["S2"],
            }],
            "practical_applications": [],
            "sources": [
                {"id": "S1", "title": "First", "url": "https://example.com/first"},
                {"id": "S2", "title": "Second", "url": "https://example.com/second"},
            ],
        }
        ContentJobRevision.objects.create(
            job=self.job, stage=ContentJob.Stage.RESEARCHING, iteration=1,
            output_data={"report": self.report},
        )
        self.sources = [
            ResearchSource.objects.create(job=self.job, title=s["title"], url=s["url"])
            for s in self.report["sources"]
        ]
        self.verifier = SourceVerifier(client=Mock())
        fetch_patcher = patch.object(self.verifier, "fetch_page")
        verify_patcher = patch.object(self.verifier, "verify_evidence")
        self.fetch = fetch_patcher.start()
        self.verify = verify_patcher.start()
        self.addCleanup(fetch_patcher.stop)
        self.addCleanup(verify_patcher.stop)
        self.fetch.side_effect = lambda url: {"url": url, "text": "Test evidence"}

    @staticmethod
    def claim(claim_id, verdict="supported"):
        return {
            "claim_id": claim_id, "verdict": verdict,
            "evidence_quote": "Test evidence" if verdict == "supported" else "",
            "reason": "Test reason",
        }

    def test_verified_claim_advances_to_writing(self):
        self.verify.side_effect = [
            {"claims": [self.claim("key_findings:0")], "relevant": True, "source_summary": "Relevant source."},
            {"claims": [self.claim("key_findings:1", "unsupported")], "relevant": False, "source_summary": "Irrelevant source."},
        ]
        revision = self.verifier.verify_job(self.job)
        self.job.refresh_from_db()
        self.sources[0].refresh_from_db()
        self.sources[1].refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.WRITING)
        self.assertEqual(self.sources[0].verification_status, ResearchSource.VerificationStatus.VERIFIED)
        self.assertEqual(self.sources[1].verification_status, ResearchSource.VerificationStatus.REJECTED)
        self.assertEqual(revision.output_data["verified_claim_ids"], ["key_findings:0"])
        self.assertEqual([s["source_id"] for s in revision.output_data["citation_sources"]], ["S1"])
        self.assertEqual([s["source_id"] for s in revision.output_data["further_reading"]], ["S2"])

    def test_job24_observed_mixed_sources_match_expected_partition(self):
        # Regression fixture based on the observed Job 24 output.
        source_urls = {
            "S1": "https://www.pearson.de/media/muster/ext/9781292139029.pdf",
            "S2": "https://oxford.edu.eu/training/sales-and-negotiation-skills/2/",
            "S3": "https://www.routledge.com/SPIN-Selling/Rackham/p/book/9781138465954",
            "S4": "https://benjaminball.com/blog/sales-discovery-questions",
            "S5": "https://go.sandler.com/bestsalespeople/insights/blog/categories/management-and-leadership/ask-dont-tell-sales-questioning-techniques-that-",
            "S6": "https://brooksgroup.com/sales-training-blog/sales-discovery-questions/",
            "S7": "https://brooksgroup.com/sales-training-blog/sales-probing-questions-uncover-buyer-needs",
        }
        self.report["sources"] = [
            {"id": sid, "title": sid, "url": url}
            for sid, url in source_urls.items()
        ]
        self.report["key_findings"] = [
            {"finding": sid, "evidence": "Context", "source_ids": [sid]}
            for sid in source_urls
        ]
        revision = self.job.revisions.get(stage=ContentJob.Stage.RESEARCHING)
        revision.output_data = {"report": self.report}
        revision.save(update_fields=["output_data"])
        self.job.research_sources.all().delete()
        for sid, url in source_urls.items():
            ResearchSource.objects.create(job=self.job, title=sid, url=url)

        def fetch(url):
            if url == source_urls["S1"]:
                raise TemporarySourceError("Unable to resolve source host.")
            if url == source_urls["S4"]:
                raise TemporarySourceError("Source response could not be read.")
            if url == source_urls["S5"]:
                raise TemporarySourceError("Unable to resolve source host.")
            return {"url": url, "text": "Test evidence"}

        def verify(source, report, text):
            sid = source["id"]
            index = list(source_urls).index(sid)
            return {"claims": [self.claim(
                f"key_findings:{index}",
                "supported" if sid in {"S2", "S6"} else "unsupported",
            )], "relevant": sid in {"S2", "S6"}, "source_summary": "Test source summary."}

        self.fetch.side_effect = fetch
        self.verify.side_effect = verify
        output = self.verifier.verify_job(self.job).output_data
        citations = {item["source_id"] for item in output["citation_sources"]}
        reading = {item["source_id"] for item in output["further_reading"]}
        self.assertSetEqual(citations, {"S2", "S6"})
        self.assertSetEqual(reading, {"S3", "S7"})
        self.assertTrue(citations.isdisjoint(reading))
        self.assertSetEqual({x["source_id"] for x in output["unverified_sources"]}, {"S1", "S4", "S5"})
        self.assertEqual(len(output["citation_sources"]), 2)
        self.assertEqual(len(output["further_reading"]), 2)
        self.assertEqual(self.fetch.call_count, 7)
        self.assertEqual(self.verify.call_count, 4)

    def test_relevant_sources_without_supported_claims_advance_to_writing(self):
        self.verify.side_effect = [
            {"claims": [self.claim("key_findings:0", "unsupported")], "relevant": True, "source_summary": "Relevant source."},
            {"claims": [self.claim("key_findings:1", "unclear")], "relevant": True, "source_summary": "Relevant source."},
        ]
        revision = self.verifier.verify_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.WRITING)
        self.assertEqual(revision.output_data["verified_claim_ids"], [])
        self.assertEqual([s["source_id"] for s in revision.output_data["citation_sources"]], ["S1", "S2"])

    def test_timeout_does_not_become_citation(self):
        self.fetch.side_effect = [
            {"url": self.sources[0].url, "text": "Test evidence"},
            TemporarySourceError("timeout"),
        ]
        self.verify.return_value = {"claims": [self.claim("key_findings:0")], "relevant": True, "source_summary": "Relevant source."}
        revision = self.verifier.verify_job(self.job)
        self.sources[1].refresh_from_db()
        self.assertEqual(self.sources[1].verification_status, ResearchSource.VerificationStatus.PENDING)
        self.assertEqual([s["source_id"] for s in revision.output_data["citation_sources"]], ["S1"])
        self.assertEqual([s["source_id"] for s in revision.output_data["unverified_sources"]], ["S2"])
        self.assertEqual(revision.output_data["further_reading"], [])

    def test_evidence_api_failure_stays_unverified_not_broken(self):
        self.verify.side_effect = [
            {"claims": [self.claim("key_findings:0")], "relevant": True, "source_summary": "Relevant source."},
            EvidenceVerificationError("Malformed evidence response"),
        ]
        revision = self.verifier.verify_job(self.job)
        self.assertEqual([s["source_id"] for s in revision.output_data["citation_sources"]], ["S1"])
        self.assertEqual(revision.output_data["further_reading"], [])
        self.assertEqual([s["source_id"] for s in revision.output_data["unverified_sources"]], ["S2"])

    def test_public_404_becomes_further_reading(self):
        self.fetch.side_effect = [
            {"url": self.sources[0].url, "text": "Test evidence"},
            PermanentSourceError("Source returned HTTP 404."),
        ]
        self.verify.return_value = {"claims": [self.claim("key_findings:0")], "relevant": True, "source_summary": "Relevant source."}
        revision = self.verifier.verify_job(self.job)
        self.assertEqual([s["source_id"] for s in revision.output_data["further_reading"]], ["S2"])
        self.assertFalse(revision.output_data["further_reading"][0]["clickable"])

    def test_cached_rejected_source_stays_in_further_reading(self):
        self.verify.side_effect = [
            {"claims": [self.claim("key_findings:0")], "relevant": True, "source_summary": "Relevant source."},
            {"claims": [self.claim("key_findings:1", "unsupported")], "relevant": False, "source_summary": "Irrelevant source."},
        ]
        first = self.verifier.verify_job(self.job)
        ContentJobRevision.objects.filter(pk=first.pk).delete()
        self.job.current_stage = ContentJob.Stage.VERIFYING_SOURCES
        self.job.save(update_fields=["current_stage"])
        self.fetch.reset_mock()
        self.verify.reset_mock()
        second = self.verifier.verify_job(self.job)
        self.fetch.assert_not_called()
        self.verify.assert_not_called()
        self.assertEqual([s["source_id"] for s in second.output_data["further_reading"]], ["S2"])

    def test_invalid_reading_urls_are_excluded(self):
        for url in ("file:///etc/passwd", "http://127.0.0.1/x", "https://user:pass@example.com/x"):
            self.assertFalse(self.verifier.is_public_reading_url(url))
        self.assertTrue(self.verifier.is_public_reading_url("https://example.com/article"))

    def test_all_timeouts_block_writing(self):
        self.fetch.side_effect = TemporarySourceError("timeout")
        with self.assertRaises(TemporarySourceError):
            self.verifier.verify_job(self.job)
        self.job.refresh_from_db()
        self.assertEqual(self.job.current_stage, ContentJob.Stage.VERIFYING_SOURCES)
        self.verify.assert_not_called()

    def test_completed_revision_is_idempotent(self):
        existing = ContentJobRevision.objects.create(
            job=self.job, stage=ContentJob.Stage.VERIFYING_SOURCES, iteration=1,
            output_data={"verified_claim_ids": ["key_findings:0"]},
        )
        result = self.verifier.verify_job(self.job)
        self.assertEqual(result.pk, existing.pk)
        self.fetch.assert_not_called()
        self.verify.assert_not_called()

    def test_retry_reuses_completed_source(self):
        self.fetch.side_effect = [
            {"url": self.sources[0].url, "text": "Test evidence"},
            TemporarySourceError("timeout"),
        ]
        self.verify.return_value = {"claims": [self.claim("key_findings:0")], "relevant": True, "source_summary": "Relevant source."}
        self.verifier.verify_job(self.job)
        # Reopen only for testing the per-source cache, not a production workflow.
        ContentJobRevision.objects.filter(
            job=self.job, stage=ContentJob.Stage.VERIFYING_SOURCES
        ).delete()
        self.job.current_stage = ContentJob.Stage.VERIFYING_SOURCES
        self.job.save(update_fields=["current_stage"])
        self.fetch.reset_mock()
        self.verify.reset_mock()
        self.fetch.side_effect = lambda url: {"url": url, "text": "Test evidence"}
        self.verify.return_value = {"claims": [self.claim("key_findings:1")], "relevant": True, "source_summary": "Relevant source."}
        revision = self.verifier.verify_job(self.job)
        self.fetch.assert_called_once_with(self.sources[1].url)
        self.verify.assert_called_once()
        self.assertEqual(revision.output_data["verified_claim_ids"], ["key_findings:0", "key_findings:1"])
