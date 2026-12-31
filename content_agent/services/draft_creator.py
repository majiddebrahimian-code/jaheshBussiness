"""Publish complete AI-generated articles directly to the existing blog."""

from copy import deepcopy
from urllib.parse import urlsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.html import escape, format_html
from django.utils.text import slugify
from django.utils import timezone

from blog.models import Post, Category
from content_agent.models import (
    ArticleRevision, ContentJob, ContentJobRevision, GeneratedAsset, SourceAccount,
)


class DraftCreator:
    @staticmethod
    def _latest(job, stage):
        return ContentJobRevision.objects.filter(
            job=job, stage=stage
        ).order_by("-iteration").first()

    @staticmethod
    def _text(value, name, limit=None):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Missing or invalid {name}.")
        value = value.strip()
        if limit is not None and len(value) > limit:
            raise ValueError(f"{name} exceeds {limit} characters.")
        return value

    @classmethod
    def _author(cls):
        author_id = getattr(settings, "CONTENT_AGENT_AUTHOR_ID", None)
        if not author_id:
            raise ValueError("CONTENT_AGENT_AUTHOR_ID is not configured.")
        user = get_user_model().objects.filter(pk=author_id, is_active=True).first()
        if user is None:
            raise ValueError("Configured content-agent author is missing or inactive.")
        return user

    @classmethod
    def _url(cls, value):
        value = cls._text(value, "reference URL")
        try:
            parts = urlsplit(value)
            if parts.scheme not in {"http", "https"} or not parts.hostname:
                raise ValueError
            if parts.username or parts.password or any(c.isspace() for c in value):
                raise ValueError
            _ = parts.port
        except ValueError:
            raise ValueError("Invalid reference URL.")
        return value

    @classmethod
    def render_article(cls, article, citations, further_reading):
        if not isinstance(article, dict) or not isinstance(article.get("blocks"), list):
            raise ValueError("Invalid article blocks.")
        if not isinstance(citations, list) or not isinstance(further_reading, list):
            raise ValueError("Invalid article references.")
        references = {}
        for source in citations:
            if not isinstance(source, dict):
                raise ValueError("Invalid citation.")
            number = source.get("number")
            if type(number) is not int or number < 1 or number in references:
                raise ValueError("Invalid or duplicate citation number.")
            references[number] = (
                cls._text(source.get("title"), "citation title"),
                cls._url(source.get("url")),
            )
        parts = []
        used = set()
        for block in article["blocks"]:
            if not isinstance(block, dict) or not isinstance(block.get("paragraphs"), list):
                raise ValueError("Invalid article block.")
            section = block.get("section")
            if section not in {"introduction", "body", "conclusion"}:
                raise ValueError("Invalid article section.")
            if section == "body":
                level = block.get("heading_level")
                if type(level) is not int or level not in (2, 3):
                    raise ValueError("Invalid article heading level.")
                heading = cls._text(block.get("heading"), "heading")
                parts.append(f"<h{level}>{escape(heading)}</h{level}>")
            for paragraph in block["paragraphs"]:
                if not isinstance(paragraph, dict):
                    raise ValueError("Invalid paragraph.")
                text = cls._text(paragraph.get("text"), "paragraph")
                numbers = paragraph.get("citation_numbers")
                if not isinstance(numbers, list) or any(
                    type(n) is not int or n not in references for n in numbers
                ):
                    raise ValueError("Paragraph references an unknown citation.")
                if len(numbers) != len(set(numbers)):
                    raise ValueError("Duplicate paragraph citation.")
                markers = []
                for number in numbers:
                    used.add(number)
                    markers.append(format_html(
                        '<sup><a href="#reference-{}">[{}]</a></sup>',
                        number, number,
                    ))
                parts.append("<p>" + str(escape(text)) + "".join(str(marker) for marker in markers) + "</p>")
        if not any(isinstance(b, dict) and b.get("paragraphs") for b in article["blocks"]):
            raise ValueError("Article body is empty.")
        if references:
            parts.append("<h2>منابع</h2><ol>")
            for number in sorted(references):
                title, url = references[number]
                parts.append(format_html(
                    '<li id="reference-{}"><a href="{}" target="_blank" rel="noopener noreferrer">{}</a></li>',
                    number, url, title,
                ))
            parts.append("</ol>")
        if further_reading:
            items = []
            seen = {url for _, url in references.values()}
            for source in further_reading:
                if not isinstance(source, dict):
                    raise ValueError("Invalid further-reading reference.")
                title = cls._text(source.get("title"), "further-reading title")
                url = cls._url(source.get("url"))
                if url in seen:
                    continue
                seen.add(url)
                publisher = source.get("publisher", "")
                label = title + (f" — {publisher}" if publisher else "")
                if source.get("clickable", True):
                    items.append(format_html(
                        '<li><a href="{}" target="_blank" rel="noopener noreferrer">{}</a></li>',
                        url, label,
                    ))
                else:
                    items.append(format_html('<li>{}</li>', label))
            if items:
                parts.append("<h2>مطالعه بیشتر</h2><ul>")
                parts.extend(items)
                parts.append("</ul>")
        return "\n".join(parts)

    @classmethod
    def _seo(cls, report):
        if not isinstance(report, dict):
            raise ValueError("SEO report is missing.")
        return {
            "slug": cls._text(report.get("slug"), "SEO slug", 250),
            "seo_title": cls._text(report.get("seo_title"), "SEO title", 60),
            "seo_description": cls._text(report.get("seo_description"), "SEO description", 160),
            "focus_keyword": cls._text(report.get("focus_keyword"), "focus keyword", 120),
        }

    def publish_for_job(self, job_id):
        account_id = ContentJob.objects.values_list(
            "source_post__account_id", flat=True
        ).get(pk=job_id)
        with transaction.atomic():
            # Serialize publication for the same source account, including duplicate checks.
            SourceAccount.objects.select_for_update().get(pk=account_id)
            job = ContentJob.objects.select_for_update().get(pk=job_id)
            if job.post_id:
                if job.post.status != Post.Status.PUBLISHED:
                    raise ValueError("Linked post exists but is not published.")
                return {"post": job.post, "created": False}
            final = self._latest(job, ContentJob.Stage.FINAL_ASSESSMENT)
            if final is None or not isinstance(final.output_data, dict):
                raise ValueError("Final assessment is missing.")
            assessment = final.output_data
            if assessment.get("status") != "assessed" or assessment.get("decision") not in {"ready_for_review", "needs_revision"}:
                raise ValueError("Final assessment is not eligible for publication.")
            if not assessment.get("validation", {}).get("passed"):
                raise ValueError("Final assessment validation did not pass.")
            llmo = self._latest(job, ContentJob.Stage.LLMO)
            asset = GeneratedAsset.objects.filter(job=job).first()
            provenance = assessment.get("provenance")
            if not isinstance(provenance, dict):
                raise ValueError("Final assessment provenance is missing.")
            if llmo is None or provenance.get("llmo_revision_id") != llmo.pk:
                raise ValueError("Final assessment does not match the latest LLMO revision.")
            if asset is None or provenance.get("banner_asset_id") != asset.pk:
                raise ValueError("Final assessment does not match the current banner.")
            if asset.status not in (GeneratedAsset.Status.GENERATED, GeneratedAsset.Status.APPROVED):
                raise ValueError("Banner is not eligible for publication.")
            if not asset.image or not asset.image.storage.exists(asset.image.name):
                raise ValueError("Banner image is missing from storage.")
            output = llmo.output_data
            if not isinstance(output, dict) or output.get("llmo_status") != "optimized":
                raise ValueError("LLMO article is not optimized.")
            article = output.get("optimized_article")
            if not isinstance(article, dict):
                raise ValueError("LLMO article is missing.")
            title = self._text(article.get("title"), "article title", 250)
            seo = self._seo(output.get("seo_report"))
            body = self.render_article(
                article, output.get("citations"), output.get("further_reading")
            )
            author = self._author()
            category = Category.objects.get(name="مقاله")
            slug = slugify(seo["slug"], allow_unicode=True)[:250].strip("-")
            if not slug:
                raise ValueError("SEO slug is invalid.")
            # Never publish a second copy merely by appending a numeric slug.
            if Post.objects.filter(title=title).exists() or Post.objects.filter(slug=slug).exists():
                raise ValueError("Possible duplicate article: title or canonical slug already exists.")
            post = Post.objects.create(
                title=title, slug=slug, author=author, category=category, body=body,
                image=asset.image.name, status=Post.Status.PUBLISHED, publish=timezone.now(),
                seo_title=seo["seo_title"], seo_description=seo["seo_description"],
                focus_keyword=seo["focus_keyword"],
            )
            snapshot = {
                "title": post.title, "slug": post.slug, "body": post.body,
                "image": post.image.name, "status": post.status,
                "author_id": post.author_id, "category_id": post.category_id,
                "publish": post.publish.isoformat(),
                "assessment_decision": assessment["decision"],
                "policy_issues": deepcopy(assessment.get("policy_issues", [])),
                "seo_title": post.seo_title,
                "seo_description": post.seo_description, "focus_keyword": post.focus_keyword,
                "optimized_article": deepcopy(article),
                "citations": deepcopy(output["citations"]),
                "further_reading": deepcopy(output["further_reading"]),
                "final_assessment_revision_id": final.pk,
                "llmo_revision_id": llmo.pk, "banner_asset_id": asset.pk,
            }
            ArticleRevision.objects.create(
                post=post, version=1,
                revision_type=ArticleRevision.RevisionType.AI_GENERATED,
                snapshot=snapshot,
                change_summary="AI-generated article published automatically after final assessment.",
                created_by=author,
            )
            job.post = post
            job.current_stage = ContentJob.Stage.COMPLETED
            job.status = ContentJob.Status.PUBLISHED
            job.completed_at = timezone.now()
            job.error_message = ""
            job.save(update_fields=[
                "post", "current_stage", "status", "completed_at", "error_message", "updated_at",
            ])
            return {"post": post, "created": True}

    def create_for_job(self, job_id):
        """Compatibility alias; this operation now publishes, never creates a draft."""
        return self.publish_for_job(job_id)


ArticlePublisher = DraftCreator
