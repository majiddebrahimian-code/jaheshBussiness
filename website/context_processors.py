from website.models import SiteSetting
import html
from django.utils.safestring import mark_safe


def site_settings(request):
    # اولین رکورد SiteSetting را برمی‌گرداند (اگر وجود نداشته باشد None)
    settings = SiteSetting.objects.first()
    if settings and settings.video_intro_body:
        unescaped_body = html.unescape(settings.video_intro_body)
        settings.video_intro_body = mark_safe(unescaped_body)
    return {"site_settings": settings}


from .forms import NewsletterForm


def newsletter_form(request):
    return {"newsletter_form": NewsletterForm()}
