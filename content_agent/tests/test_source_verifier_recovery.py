from unittest.mock import Mock, patch
import fitz
from django.test import SimpleTestCase
from content_agent.services.source_verifier import SourceVerifier, PermanentSourceError


class PDFSourceTests(SimpleTestCase):
    def test_pdf_text_is_extracted(self):
        document = fitz.open()
        page = document.new_page()
        for i in range(10):
            page.insert_text((50, 50 + i * 20), "Research evidence about effective questions.")
        data = document.tobytes()
        document.close()
        response = Mock(status_code=200, ok=True, is_redirect=False)
        response.headers = {"Content-Type": "application/pdf"}
        response.iter_content.return_value = [data]
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        session = Mock()
        session.__enter__ = Mock(return_value=session)
        session.__exit__ = Mock(return_value=False)
        session.get.return_value = response
        verifier = SourceVerifier(client=Mock())
        with patch("content_agent.services.source_verifier.requests.Session", return_value=session), patch.object(verifier, "validate_url"):
            result = verifier.fetch_page("https://example.com/paper.pdf")
        self.assertIn("Research evidence", result["text"])

    def test_broken_pdf_is_rejected(self):
        response = Mock(status_code=200, ok=True, is_redirect=False)
        response.headers = {"Content-Type": "application/pdf"}
        response.iter_content.return_value = [b"%PDF-invalid"]
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        session = Mock()
        session.__enter__ = Mock(return_value=session)
        session.__exit__ = Mock(return_value=False)
        session.get.return_value = response
        verifier = SourceVerifier(client=Mock())
        with patch("content_agent.services.source_verifier.requests.Session", return_value=session), patch.object(verifier, "validate_url"):
            with self.assertRaises(PermanentSourceError):
                verifier.fetch_page("https://example.com/paper.pdf")
