from unittest import TestCase
from content_agent.services.citation_service import CitationService
from content_agent.services.draft_creator import DraftCreator

class SourceDisplayPolicyTests(TestCase):
    def test_all_relevant_sources_are_kept_even_without_inline_citations(self):
        draft = {"title": "عنوان", "blocks": [{"heading": "", "paragraphs": [{"text": "متن", "claim_ids": []}]}]}
        source_map = {"S1": {"source_id": "S1", "title": "منبع مرتبط", "url": "https://example.com/a"}}
        _, refs = CitationService.attach_citations(draft, [], source_map)
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["title"], "منبع مرتبط")

    def test_broken_reading_source_is_plain_text(self):
        draft = {"blocks": [{"section": "introduction", "heading": "", "paragraphs": [{"text": "متن", "citation_numbers": []}]}]}
        html = DraftCreator.render_article(draft, [], [{"title": "Broken source", "publisher": "Publisher", "url": "https://example.com/broken", "clickable": False}])
        self.assertIn("Broken source", html)
        self.assertIn("Publisher", html)
        self.assertNotIn("https://example.com/broken", html)
        self.assertNotIn("<a ", html)

    def test_accessible_irrelevant_source_remains_clickable(self):
        draft = {"blocks": [{"section": "introduction", "heading": "", "paragraphs": [{"text": "متن", "citation_numbers": []}]}]}
        html = DraftCreator.render_article(draft, [], [{"title": "Other source", "publisher": "Publisher", "url": "https://example.com/other", "clickable": True}])
        self.assertIn('<a href="https://example.com/other"', html)
