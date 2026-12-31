"""Deterministic inline citations for verified article claims."""


class CitationService:
    @staticmethod
    def attach_citations(draft, verified_claims, citation_map):
        """Return a copied draft and references in first-use order."""
        claim_sources = {
            claim["claim_id"]: sorted({
                evidence["source_id"] for evidence in claim["evidence"]
            })
            for claim in verified_claims
        }
        numbers = {}
        references = []
        blocks = []
        for block in draft["blocks"]:
            paragraphs = []
            for paragraph in block["paragraphs"]:
                source_ids = sorted({
                    source_id
                    for claim_id in paragraph["claim_ids"]
                    for source_id in claim_sources[claim_id]
                })
                citation_numbers = []
                for source_id in source_ids:
                    if source_id not in numbers:
                        reference = dict(citation_map[source_id])
                        if not reference.get("title") or not reference.get("url"):
                            raise ValueError(f"Incomplete citation: {source_id}")
                        number = len(references) + 1
                        numbers[source_id] = number
                        reference["number"] = number
                        references.append(reference)
                    citation_numbers.append(numbers[source_id])
                paragraphs.append({**paragraph, "citation_numbers": sorted(citation_numbers)})
            blocks.append({**block, "paragraphs": paragraphs})
        # Keep every relevant source in the main reference list, even if the
        # model did not attach an inline claim to it.
        for source_id, source in citation_map.items():
            if source_id not in numbers:
                reference = dict(source)
                if not reference.get("title") or not reference.get("url"):
                    raise ValueError(f"Incomplete citation: {source_id}")
                reference["number"] = len(references) + 1
                references.append(reference)
        return {**draft, "blocks": blocks}, references

    @staticmethod
    def build_article_text(draft, citations, further_reading=None):
        """Build plain-text article; links are text, not Markdown markup."""
        parts = [draft["title"].strip()]
        for block in draft["blocks"]:
            if block["heading"].strip():
                parts.append(block["heading"].strip())
            for paragraph in block["paragraphs"]:
                text = paragraph["text"].strip()
                markers = " ".join(
                    f"[{number}]" for number in paragraph["citation_numbers"]
                )
                parts.append(f"{text} {markers}" if markers else text)
        if citations:
            parts.append("منابع")
            for source in citations:
                publisher = source.get("publisher") or ""
                label = source["title"]
                if publisher.strip():
                    label += f" — {publisher.strip()}"
                parts.append(f"[{source['number']}] {label}\n{source['url']}")
        if further_reading:
            parts.append("مطالعه بیشتر")
            for source in further_reading:
                label = source["title"]
                if source.get("publisher"):
                    label += f" — {source['publisher']}"
                if source.get("clickable", True):
                    label += f"\n{source['url']}"
                parts.append(label)
        return "\n\n".join(parts)
