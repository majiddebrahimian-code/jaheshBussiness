from django.contrib import admin

# Register your models here.

from .models import Category, Post
from django_summernote.admin import SummernoteModelAdmin


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Post)
class PostAdmin(SummernoteModelAdmin):
    list_display = ("title", "author", "category", "status", "publish")
    list_filter = ("status", "category", "author", "publish")
    search_fields = ("title", "body")
    prepopulated_fields = {"slug": ("title",)}
    raw_id_fields = ("author",)
    date_hierarchy = "publish"
    ordering = ("status", "-publish")
    fieldsets = (
        ("محتوا", {"fields": ("title", "slug", "author", "category", "body", "image")}),
        ("وضعیت", {"fields": ("status", "publish")}),
    )

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        if request.user.is_superuser:
            return qs
        return qs.filter(author=request.user)

    def save_model(self, request, obj, form, change):
        if not obj.pk:
            obj.author = request.user
        super().save_model(request, obj, form, change)
