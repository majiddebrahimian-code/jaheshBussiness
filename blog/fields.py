"""Summernote field with narrowly scoped article-reference support."""
import re
import bleach
from django.db import models
from django_summernote.fields import SummernoteTextField, ALLOWED_TAGS, ATTRIBUTES, STYLES

REFERENCE_ID = re.compile(r"reference-[1-9][0-9]{0,8}")


def article_attribute(tag, name, value):
    if name in ATTRIBUTES.get("*", ()) or name in ATTRIBUTES.get(tag, ()):
        return True
    if tag == "li" and name == "id":
        return bool(REFERENCE_ID.fullmatch(value))
    if tag == "a" and name == "target":
        return value == "_blank"
    if tag == "a" and name == "rel":
        return value == "noopener noreferrer"
    return False


class ArticleBodyField(SummernoteTextField):
    def to_python(self, value):
        value = models.TextField.to_python(self, value)
        if value is None:
            return None
        return bleach.clean(value, tags=ALLOWED_TAGS,
                            attributes=article_attribute, styles=STYLES)
