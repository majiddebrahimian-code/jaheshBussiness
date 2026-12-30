"""Design, generate and persist article banners independently of orchestration."""

import json
import logging
import os
from pathlib import Path
from uuid import uuid4

from django.core.files.base import ContentFile
from django.db import transaction

from content_agent.models import ContentJob, GeneratedAsset

from content_agent.services.gapgpt_client import GapGPTClient
from content_agent.services.image_generator import ImageGenerator


logger = logging.getLogger(__name__)


class BannerMaker:
    MAX_TOKENS = 1200
    TEXT_FREE_CONSTRAINT = (
        "No text, letters, numbers, typography, logos, watermarks, signage, "
        "labels, legible documents, or user interface text anywhere in the image."
    )

    def __init__(self, client=None, image_generator=None):
        self.client = client if client is not None else GapGPTClient()
        self.image_generator = image_generator

    @staticmethod
    def load_prompt():
        path = Path(__file__).resolve().parent.parent / "prompts" / "banner_designer.txt"
        return path.read_text(encoding="utf-8").strip()

    @staticmethod
    def build_payload(article):
        if not isinstance(article, dict):
            raise ValueError("Article must be an object.")
        title = article.get("title")
        blocks = article.get("blocks")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Article title is required.")
        if not isinstance(blocks, list) or not blocks:
            raise ValueError("Article blocks are required.")
        clean_blocks = []
        for block in blocks:
            if not isinstance(block, dict) or not isinstance(block.get("paragraphs"), list):
                raise ValueError("Invalid article block.")
            heading = block.get("heading", "")
            if not isinstance(heading, str):
                raise ValueError("Invalid article heading.")
            paragraphs = []
            for paragraph in block["paragraphs"]:
                if not isinstance(paragraph, dict):
                    raise ValueError("Invalid article paragraph.")
                value = paragraph.get("text")
                if not isinstance(value, str) or not value.strip():
                    raise ValueError("Article paragraph text is required.")
                paragraphs.append(value.strip())
            if paragraphs:
                clean_blocks.append({"heading": heading.strip(), "paragraphs": paragraphs})
        if not clean_blocks:
            raise ValueError("Article contains no paragraphs.")
        return {"title": title.strip(), "blocks": clean_blocks}

    @classmethod
    def validate_result(cls, result):
        fields = {"central_concept", "visual_metaphor", "image_prompt", "alt_text"}
        if not isinstance(result, dict) or set(result) != fields:
            raise ValueError("Banner brief must contain exactly four required fields.")
        limits = {"central_concept": 500, "visual_metaphor": 600,
                  "image_prompt": 3000, "alt_text": 300}
        cleaned = {}
        for field, limit in limits.items():
            value = result[field]
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
                raise ValueError(f"Invalid banner brief field: {field}.")
            cleaned[field] = value.strip()
        cleaned["image_prompt"] += "\n\nMandatory image constraint: " + cls.TEXT_FREE_CONSTRAINT
        return cleaned

    def design(self, article, model=None):
        payload = self.build_payload(article)
        model = model or os.getenv("GAPGPT_BANNER_DESIGNER_MODEL") or self.client.DEFAULT_MODEL
        response = self.client.chat(
            model=model,
            messages=[
                {"role": "system", "content": self.load_prompt()},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            response_format={"type": "json_object"},
            max_tokens=self.MAX_TOKENS,
        )
        try:
            result = json.loads(response.choices[0].message.content)
        except (AttributeError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Malformed banner designer response.") from exc
        return self.validate_result(result)

    @staticmethod
    def _serialize_usage(usage):
        """Convert the SDK usage object to JSON-compatible metadata."""
        if usage is None:
            return None
        if isinstance(usage, dict):
            return usage
        if hasattr(usage, "model_dump"):
            return usage.model_dump(mode="json")
        if hasattr(usage, "dict"):
            return usage.dict()
        raise ValueError("Unsupported image usage metadata.")

    def generate_for_job(
        self, job_id, *, designer_model=None, image_model=None,
        size=None, quality=None,
    ):
        """Return {'asset': GeneratedAsset, 'created': bool}.

        The job row is locked throughout the paid request on databases that
        support SELECT FOR UPDATE. Existing assets are never regenerated.
        This service does not change job status/stage or the blog post.
        """
        stored_file = None
        storage = None
        try:
            with transaction.atomic():
                job = ContentJob.objects.select_for_update().get(pk=job_id)
                existing = GeneratedAsset.objects.filter(job=job).first()
                if existing is not None:
                    if not existing.image.name or not existing.image.storage.exists(
                        existing.image.name
                    ):
                        raise ValueError(
                            f"Job {job.pk} has an asset but its image is missing. "
                            "Inspect the asset before attempting recovery."
                        )
                    return {"asset": existing, "created": False}

                revision = (
                    job.revisions.filter(stage=ContentJob.Stage.LLMO)
                    .order_by("-iteration").first()
                )
                if revision is None:
                    raise ValueError(f"Job {job.pk} has no LLMO revision.")
                output = revision.output_data
                if not isinstance(output, dict) or not isinstance(
                    output.get("optimized_article"), dict
                ):
                    raise ValueError("Latest LLMO revision has no optimized article.")
                article = output["optimized_article"]
                # Validate before any paid API call.
                self.build_payload(article)
                resolved_designer_model = (
                    designer_model or os.getenv("GAPGPT_BANNER_DESIGNER_MODEL")
                    or self.client.DEFAULT_MODEL
                )
                brief = self.design(article, model=resolved_designer_model)
                generator = self.image_generator
                if generator is None:
                    generator = ImageGenerator()
                generated = generator.generate(
                    brief["image_prompt"], model=image_model, size=size, quality=quality
                )
                extension = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}[
                    generated["format"]
                ]
                metadata = {
                    "central_concept": brief["central_concept"],
                    "visual_metaphor": brief["visual_metaphor"],
                    "alt_text": brief["alt_text"],
                    "designer_model": resolved_designer_model,
                    "image_model": generated["model"],
                    "requested_size": generated["requested_size"],
                    "quality": generated["quality"],
                    "width": generated["width"],
                    "height": generated["height"],
                    "format": generated["format"],
                    "usage": self._serialize_usage(generated.get("usage")),
                    "llmo_revision_id": revision.pk,
                    "llmo_iteration": revision.iteration,
                }
                asset = GeneratedAsset(
                    job=job, prompt=brief["image_prompt"], metadata=metadata,
                    status=GeneratedAsset.Status.GENERATED,
                )
                storage = asset.image.storage
                filename = f"job_{job.pk}_{uuid4().hex}.{extension}"
                asset.image.save(
                    filename, ContentFile(generated["image_bytes"]), save=False
                )
                stored_file = asset.image.name
                asset.save(force_insert=True)
            return {"asset": asset, "created": True}
        except Exception:
            # Django storage is not transactional; remove the file if the
            # database transaction or commit fails after a successful write.
            if stored_file and storage is not None:
                try:
                    storage.delete(stored_file)
                except Exception:
                    logger.exception("Could not clean up banner file %s", stored_file)
            raise
