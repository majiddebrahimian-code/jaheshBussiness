import json
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .gapgpt_client import GapGPTClient


class Researcher:

    def __init__(self):
        self.client = GapGPTClient()

    def load_prompt(self):
        prompt_path = (
            Path(__file__).resolve().parent.parent
            / "prompts"
            / "researcher.txt"
        )

        return prompt_path.read_text(encoding="utf-8")

    @staticmethod
    def normalize_url(url):
        parts = urlsplit(url)

        return urlunsplit((
            parts.scheme.lower(),
            parts.netloc.lower(),
            parts.path.rstrip("/"),
            "",
            "",
        ))

    def research(self, post_text, topic, analysis):
        input_data = {
            "original_post": post_text,
            "identified_topic": topic,
            "content_analysis": analysis,
        }

        response = self.client.research_with_web_search(
            instructions=self.load_prompt(),
            input_text=json.dumps(
                input_data,
                ensure_ascii=False,
            ),
            max_output_tokens=2500,
        )

        search_calls = [
            item
            for item in response.output
            if item.type == "web_search_call"
        ]

        if not search_calls:
            raise ValueError("No web search was performed.")

        if not all(
            item.status == "completed"
            for item in search_calls
        ):
            raise ValueError("Web search was not completed.")

        citations = []

        for item in response.output:
            if item.type != "message":
                continue

            for content in item.content:
                if content.type != "output_text":
                    continue

                for annotation in content.annotations:
                    if annotation.type == "url_citation":
                        citations.append({
                            "title": annotation.title,
                            "url": annotation.url,
                        })

        report = json.loads(response.output_text)

        cited_urls = {
            self.normalize_url(citation["url"])
            for citation in citations
        }
        print("REPORT SOURCES:", report.get("sources", []))
        print("REAL CITATIONS:", citations)
        
        for source in report.get("sources", []):
            source_url = self.normalize_url(source["url"])

            if source_url not in cited_urls:
                raise ValueError(
                    f"Source not found in web citations: "
                    f"{source['url']}"
                )

            source["verification_status"] = "pending"

        return {
            "report": report,
            "citations": citations,
        }