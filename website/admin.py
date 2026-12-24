from django.contrib import admin

# Register your models here.
from django.contrib import admin
from website.models import *

from django_summernote.admin import SummernoteModelAdmin


from django.contrib import admin
from .models import SiteSetting


@admin.register(SiteSetting)
class SiteSettingAdmin(admin.ModelAdmin):
    fieldsets = (
        (
            "اسلایدر",
            {"fields": ("hero_title", "hero_subject", "hero_descr", "hero_pic")},
        ),
        (
            "ویدیوی معرفی",
            {"fields": ("video_intro_title", "video_intro_body", "video_intro_link")},
        ),
        ("CTA (فراخوان به اقدام)", {"fields": ("cta_title", "cta_body")}),
        (
            "فوتر",
            {
                "fields": (
                    "footer_phone",
                    "footer_email",
                    "footer_address",
                    "footer_copyright",
                )
            },
        ),
        (
            "تصاویر صفحات",
            {
                "fields": (
                    "about_us_pic",
                    "services_pic",
                    "blog_pic",
                    "contact_us_pic",
                    "career_pic",
                )
            },
        ),
        (
            "لوگو و آیکون‌ها",
            {"fields": ("website_favicon", "website_logo", "website_loading_pic")},
        ),
        ("شبکه‌های اجتماعی", {"fields": ("instagram_link", "linkedin_link")}),
        ("سایر تنظیمات", {"fields": ("site_title", "working_hours")}),
    )


@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "desc_preview")
    search_fields = ("title",)
    list_display_links = ("title",)

    def desc_preview(self, obj):
        return obj.desc[:50] + "..." if len(obj.desc) > 50 else obj.desc

    desc_preview.short_description = "پیش‌نمایش توضیح"


@admin.register(Milestone)
class MilestoneAdmin(admin.ModelAdmin):
    list_display = ("id", "year", "title")
    list_filter = ("year",)
    search_fields = ("title", "body")
    list_display_links = ("title",)


class AboutUsAdmin(SummernoteModelAdmin):
    list_display = ("id", "title", "body_preview")
    search_fields = ("title",)
    list_display_links = ("title",)

    def body_preview(self, obj):
        return obj.body[:50] + "..." if len(obj.body) > 50 else obj.body

    body_preview.short_description = "پیش‌نمایش متن"


admin.site.register(AboutUs, AboutUsAdmin)


@admin.register(ContactUs)
class ContactUsAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "subject", "created_at")
    list_filter = ("created_at",)
    search_fields = ("name", "phone", "subject", "body")
    readonly_fields = ("created_at",)


@admin.register(WhyJoinUs)
class WhyJoinUsAdmin(admin.ModelAdmin):
    list_display = ("title", "order")
    list_editable = ("order",)
    search_fields = ("title",)


@admin.register(Career)
class CareerAdmin(admin.ModelAdmin):
    list_display = ("name", "last_name", "email", "phone", "created_at")
    search_fields = ("name", "last_name", "email")
    list_filter = ("created_at",)


@admin.register(Counter)
class CounterAdmin(admin.ModelAdmin):
    fields = ("coffee", "customer", "active", "project")

    def has_add_permission(self, request):
        """اگر یک رکورد موجود باشد، دکمه 'Add' حذف می‌شود"""
        if Counter.objects.exists():
            return False
        return super().has_add_permission(request)

    def save_model(self, request, obj, form, change):
        """هنگام ذخیره، اگر رکورد جدید باشد و قبلاً رکوردی وجود داشته باشد، خطا بده"""
        if not change and Counter.objects.exists():
            raise ValidationError(
                "تنها یک رکورد برای آمار سایت می‌تواند وجود داشته باشد."
            )
        super().save_model(request, obj, form, change)


@admin.register(CustomerSatisfaction)
class CustomerSatisfactionAdmin(admin.ModelAdmin):
    list_display = ("name", "role", "body_preview")
    search_fields = ("name", "role")

    def body_preview(self, obj):
        return obj.body[:50] + "..." if len(obj.body) > 50 else obj.body

    body_preview.short_description = "پیش‌نمایش نظر"


@admin.register(TeamMember)
class TeamMemberAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "role", "profile_pic_preview")
    list_display_links = ("name",)
    search_fields = ("name", "role")
    list_filter = ("role",)
    fieldsets = (
        ("اطلاعات اصلی", {"fields": ("name", "role", "profile_pic", "biography")}),
    )

    def profile_pic_preview(self, obj):
        if obj.profile_pic:
            from django.utils.html import format_html

            return format_html(
                '<img src="{}" style="width: 50px; height: 50px; border-radius: 50%;" />',
                obj.profile_pic.url,
            )
        return "بدون تصویر"

    profile_pic_preview.short_description = "تصویر"


@admin.register(Newsletter)
class NewsletterAdmin(admin.ModelAdmin):
    list_display = ("email", "ip", "browser", "created_at")
    search_fields = ("email", "ip")
    list_filter = ("created_at",)
