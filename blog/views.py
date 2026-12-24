from django.utils import timezone
from django.shortcuts import render, get_object_or_404
from django.views.generic import ListView, DetailView
from blog.models import Post, Category, Comment
from django.db import models
from django.utils.html import strip_tags

from blog.forms import CommentForm
from django.contrib import messages
from django.shortcuts import redirect


class PostListView(ListView):
    model = Post
    template_name = "blog/blog_list.html"
    context_object_name = "posts"
    paginate_by = 6
    ordering = ["-publish"]
    pk_url_kwarg = "pk"

    def get_queryset(self):
        queryset = Post.objects.visible_to_visitors()
        # جستجو بر اساس کلمه کلیدی
        query = self.request.GET.get("q", "").strip()
        category_slug = self.request.GET.get("category", "").strip()
        author_username = self.request.GET.get("author", "").strip()
        if query:
            queryset = queryset.filter(title__icontains=query)
        if category_slug:
            queryset = queryset.filter(category__slug=category_slug)
        if author_username:
            queryset = queryset.filter(author__username=author_username)
        return queryset.order_by("-publish")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        visible_posts = Post.objects.visible_to_visitors()
        context["categories"] = Category.objects.annotate(
            post_count=models.Count(
                "posts",
                filter=models.Q(
                    posts__status="published",
                    posts__deleted_at__isnull=True,
                    posts__publish__lte=timezone.now(),
                ),
            )
        )
        context["recent_posts"] = visible_posts[:5]
        context["total_posts"] = visible_posts.count()
        context["query"] = self.request.GET.get("q", "").strip()
        context["active_category"] = self.request.GET.get("category", "").strip()
        return context


class PostDetailView(DetailView):
    model = Post
    template_name = "blog/blog_detail.html"
    context_object_name = "post"
    pk_url_kwarg = "pk"

    def get_queryset(self):
        return Post.objects.visible_to_visitors()

    def get_object(self, queryset=None):
        return get_object_or_404(self.get_queryset(), pk=self.kwargs.get(self.pk_url_kwarg))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        from .models import Category
        from django.db.models import Count

        context["categories"] = Category.objects.annotate(
            post_count=Count("posts", filter=models.Q(posts__status="published"))
        )
        context["recent_posts"] = Post.objects.visible_to_visitors()[:5]
        context["comments"] = self.get_object().comments.filter(status="approved")
        context["comment_form"] = CommentForm()
        post = context["post"]
        context["seo_description"] = post.seo_description.strip() or " ".join(strip_tags(post.body).split())[:160]
        context["seo_canonical_url"] = post.canonical_url.strip() or self.request.build_absolute_uri(post.get_absolute_url())
        share_image = post.og_image or post.image
        context["seo_image_url"] = self.request.build_absolute_uri(share_image.url) if share_image else ""
        return context

    def post(self, request, *args, **kwargs):
        post = self.get_object()
        form = CommentForm(request.POST)
        if form.is_valid():
            comment = form.save(commit=False)
            comment.post = post
            comment.save()
            messages.success(
                request, "دیدگاه شما با موفقیت ثبت شد و پس از تایید نمایش داده می‌شود."
            )
            return redirect(request.path)
        context = self.get_context_data()
        context["comment_form"] = form
        return self.render_to_response(context)
