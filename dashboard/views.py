import csv
from django.db import transaction
from content_agent.models import SourceAccount, SourcePost
# جدید
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.views.decorators.http import require_POST
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib.auth import get_user_model, login, logout, authenticate
from blog.models import Post, Category, Comment


from django.contrib.auth.models import Group


from website.models import (
    SiteSetting,
    ContactUs,
    Newsletter,
    Career,
    TeamMember,
    Service,
    CustomerSatisfaction,
    AboutUs,
    Milestone,
    Counter,
    WhyJoinUs,
)
from .audit import changed_fields, log_action, snapshot
from .permissions import (
    blog_manager_required,
    can_manage_blog,
    dashboard_staff_required,
    website_manager_required,
    messages_manager_required,
    users_manager_required,
    DASHBOARD_MENUS,
)
from .forms import (
    PostForm,
    CategoryForm,
    SiteSettingForm,
    TeamMemberForm,
    ServiceForm,
    CustomerSatisfactionForm,
    UserCreateForm,
    UserEditForm,
    UserPasswordResetForm,
    AboutUsForm,
    MilestoneForm,
    CounterForm,
    WhyJoinUsForm,
    ContactManagementForm,
    CareerManagementForm,
)




User = get_user_model()


@login_required
def index(request):
    context = {
        "total_posts": Post.objects.count(),
        "total_categories": Category.objects.count(),
        "total_contacts": ContactUs.objects.count(),
        "total_newsletter": Newsletter.objects.count(),
        "total_careers": Career.objects.count(),
        "total_users": User.objects.count(),
        "recent_contacts": ContactUs.objects.order_by("-created_at")[:5],
        "recent_posts": Post.objects.order_by("-created")[:5],
    }
    return render(request, "dashboard/index.html", context)


@login_required
@dashboard_staff_required
def post_list(request):
    posts = Post.objects.active().select_related("author", "category")
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    category_id = request.GET.get("category", "")
    if query:
        posts = posts.filter(title__icontains=query)
    if status in Post.Status.values:
        posts = posts.filter(status=status)
    if category_id.isdigit():
        posts = posts.filter(category_id=category_id)
    paginator = Paginator(posts.order_by("-publish"), 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/blog/post_list.html",
        {
            "page_obj": page_obj,
            "posts": page_obj.object_list,
            "categories": Category.objects.order_by("name"),
            "statuses": Post.Status.choices,
            "selected_status": status,
            "selected_category": category_id,
            "query": query,
            "can_manage_blog": can_manage_blog(request.user),
        },
    )

from django.utils import timezone
from django.utils.text import slugify


def _unique_post_slug(title, exclude_pk=None):
    max_length = Post._meta.get_field("slug").max_length
    base_slug = (slugify(title, allow_unicode=True) or "post")[:max_length]
    slug = base_slug
    suffix = 1
    queryset = Post.objects.all()
    if exclude_pk:
        queryset = queryset.exclude(pk=exclude_pk)
    while queryset.filter(slug=slug).exists():
        ending = f"-{suffix}"
        slug = f"{base_slug[:max_length - len(ending)]}{ending}"
        suffix += 1
    return slug


@login_required
@blog_manager_required
def post_create(request):
    if request.method == "POST":
        form = PostForm(request.POST, request.FILES)
        if form.is_valid():
            post = form.save(commit=False)
            post.author = request.user
            post.slug = _unique_post_slug(post.title)
            post.save()
            log_action(request, "blog.post.created", post, {"after": snapshot(post)})
            messages.success(request, "پست با موفقیت ایجاد شد.")
            return redirect("dashboard:post_list")
    else:
        form = PostForm()
    return render(request, "dashboard/blog/post_form.html", {"form": form, "title": "پست جدید"})

@login_required
@blog_manager_required
def post_edit(request, pk):
    post = get_object_or_404(Post.objects.active(), pk=pk)
    if request.method == "POST":
        before = snapshot(post)
        form = PostForm(request.POST, request.FILES, instance=post)
        if form.is_valid():
            post = form.save()
            log_action(request, "blog.post.updated", post, changed_fields(before, snapshot(post)))
            messages.success(request, "پست با موفقیت ویرایش شد.")
            return redirect("dashboard:post_list")
    else:
        form = PostForm(instance=post)
    return render(request, "dashboard/blog/post_form.html", {"form": form, "title": "ویرایش پست"})

@login_required
@blog_manager_required
def post_delete(request, pk):
    post = get_object_or_404(Post.objects.active(), pk=pk)
    if request.method == "POST":
        before = snapshot(post)
        post.move_to_trash(request.user)
        log_action(request, "blog.post.trashed", post, changed_fields(before, snapshot(post)))
        messages.success(request, "پست به سطل زباله منتقل شد.")
        return redirect("dashboard:post_list")
    return render(request, "dashboard/blog/post_confirm_delete.html", {"post": post})

@login_required
@blog_manager_required
def post_trash(request):
    posts = Post.objects.filter(deleted_at__isnull=False).select_related(
        "author", "category", "deleted_by"
    )
    paginator = Paginator(posts.order_by("-deleted_at"), 20)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/blog/post_trash.html",
        {"posts": page_obj.object_list, "page_obj": page_obj},
    )


@login_required
@blog_manager_required
@require_POST
def post_restore(request, pk):
    post = get_object_or_404(Post.objects.filter(deleted_at__isnull=False), pk=pk)
    before = snapshot(post)
    post.restore_from_trash()
    log_action(request, "blog.post.restored", post, changed_fields(before, snapshot(post)))
    messages.success(request, "پست بازیابی شد.")
    return redirect("dashboard:post_trash")


@login_required
@blog_manager_required
def post_permanent_delete(request, pk):
    if not request.user.is_superuser:
        raise PermissionDenied("Only a superuser can permanently delete a post.")
    post = get_object_or_404(Post.objects.filter(deleted_at__isnull=False), pk=pk)
    if request.method == "POST":
        log_action(request, "blog.post.permanently_deleted", post, {"before": snapshot(post)})
        post.delete()
        messages.success(request, "پست برای همیشه حذف شد.")
        return redirect("dashboard:post_trash")
    return render(
        request,
        "dashboard/blog/post_confirm_delete.html",
        {"post": post, "permanent": True},
    )


# ============================ category area

from blog.models import Post, Category


@login_required
@blog_manager_required
def category_list(request):
    categories = Category.objects.annotate(
        post_count=Count("posts", filter=Q(posts__deleted_at__isnull=True))
    )
    return render(request, "dashboard/blog/category_list.html", {"categories": categories})

@login_required
@blog_manager_required
def category_create(request):
    if request.method == "POST":
        form = CategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            log_action(request, "blog.category.created", category, {"after": snapshot(category)})
            messages.success(request, "دسته‌بندی با موفقیت ایجاد شد.")
            return redirect("dashboard:category_list")
    else:
        form = CategoryForm()
    return render(request, "dashboard/blog/category_form.html", {"form": form, "title": "دسته‌بندی جدید"})

@login_required
@blog_manager_required
def category_edit(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if request.method == "POST":
        before = snapshot(category)
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            category = form.save()
            log_action(request, "blog.category.updated", category, changed_fields(before, snapshot(category)))
            messages.success(request, "دسته‌بندی با موفقیت ویرایش شد.")
            return redirect("dashboard:category_list")
    else:
        form = CategoryForm(instance=category)
    return render(request, "dashboard/blog/category_form.html", {"form": form, "title": "ویرایش دسته‌بندی"})

@login_required
@blog_manager_required
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if request.method == "POST":
        log_action(request, "blog.category.deleted", category, {"before": snapshot(category)})
        category.delete()
        messages.success(request, "دسته‌بندی با موفقیت حذف شد.")
        return redirect("dashboard:category_list")
    return render(request, "dashboard/blog/category_confirm_delete.html", {"category": category})

SITE_SETTING_IMAGE_FIELDS = {
    "hero_pic", "website_favicon", "website_logo", "website_loading_pic",
    "about_us_pic", "services_pic", "blog_pic", "contact_us_pic", "career_pic",
    "home_case_image",
}


def _sync_content_agent_account(username, external_id, fetch_count):
    """Synchronize the single configured X account without discarding history."""
    username = (username or "").strip().lstrip("@")
    external_id = (external_id or "").strip()
    if not username:
        SourceAccount.objects.filter(is_active=True).update(is_active=False)
        return None

    account = SourceAccount.objects.filter(username__iexact=username).first()
    id_account = (
        SourceAccount.objects.filter(external_id=external_id).first()
        if external_id else None
    )

    if account and id_account and account.pk != id_account.pk:
        raise ValueError("این شناسه X قبلاً برای نام کاربری دیگری ثبت شده است.")

    if account and account.external_id and external_id and account.external_id != external_id:
        if SourcePost.objects.filter(account=account).exists():
            raise ValueError("شناسه حساب دارای توییت‌های ثبت‌شده قابل تغییر نیست.")
        account.external_id = external_id
    elif account is None:
        account = id_account or SourceAccount()
        account.username = username

    if external_id:
        account.external_id = external_id

    account.initial_fetch_count = fetch_count
    account.is_active = bool(external_id and account.external_id)
    account.save()

    SourceAccount.objects.filter(is_active=True).exclude(pk=account.pk).update(
        is_active=False
    )
    return account


@login_required
@website_manager_required
def site_setting(request):
    setting = SiteSetting.objects.first()

    if request.method == "POST":
        # Preserve the existing separate image-removal action.
        remove_field = request.POST.get("remove_image", "")
        if remove_field:
            if remove_field not in SITE_SETTING_IMAGE_FIELDS:
                return redirect("dashboard:site_setting")
            if setting and getattr(setting, remove_field):
                before = snapshot(setting)
                image = getattr(setting, remove_field)
                image.delete(save=False)
                setattr(setting, remove_field, None)
                setting.save(update_fields=[remove_field])
                log_action(
                    request, "website.settings.image_removed", setting,
                    {"field": remove_field, "changes": changed_fields(before, snapshot(setting))}
                )
                messages.success(request, "تصویر با موفقیت حذف شد.")
            return redirect("dashboard:site_setting")

        before = snapshot(setting) if setting else {}
        form = SiteSettingForm(request.POST, request.FILES, instance=setting)
        if form.is_valid():
            username = (form.cleaned_data.get("x_username") or "").strip().lstrip("@")
            external_id = (form.cleaned_data.get("x_user_id") or "").strip()
            account = SourceAccount.objects.filter(username__iexact=username).first() if username else None
            id_account = SourceAccount.objects.filter(external_id=external_id).first() if external_id else None
            if account and id_account and account.pk != id_account.pk:
                form.add_error("x_user_id", "این شناسه X قبلاً برای نام کاربری دیگری ثبت شده است.")
            elif account and account.external_id and external_id and account.external_id != external_id and SourcePost.objects.filter(account=account).exists():
                form.add_error("x_user_id", "شناسه حساب دارای توییت‌های ثبت‌شده قابل تغییر نیست.")
            else:
                with transaction.atomic():
                    setting = form.save(commit=False)
                    setting.x_username = (setting.x_username or "").strip()
                    setting.save()
                    form.save_m2m()
                    fetch_count = form.cleaned_data.get("initial_fetch_count")
                    if fetch_count is None:
                        fetch_count = 10
                    _sync_content_agent_account(
                        setting.x_username,
                        form.cleaned_data.get("x_user_id"),
                        fetch_count,
                    )

                    action = "website.settings.created" if not before else "website.settings.updated"
                    changes = {"after": snapshot(setting)} if not before else changed_fields(before, snapshot(setting))
                    log_action(request, action, setting, changes)

                messages.success(request, "تنظیمات سایت با موفقیت ذخیره شد.")
                return redirect("dashboard:site_setting")
    else:
        form = SiteSettingForm(instance=setting)
        if setting and setting.x_username:
            account = SourceAccount.objects.filter(username__iexact=setting.x_username.strip()).first()
            if account:
                form.initial["initial_fetch_count"] = account.initial_fetch_count
                form.initial["x_user_id"] = account.external_id or ""

    return render(request, "dashboard/website/site_setting.html", {"form": form})


@login_required
@website_manager_required
def team_list(request):
    members = TeamMember.objects.all()
    return render(request, "dashboard/website/team_list.html", {"members": members})


@login_required
@website_manager_required
def team_create(request):
    if request.method == "POST":
        form = TeamMemberForm(request.POST, request.FILES)
        if form.is_valid():
            member = form.save()
            log_action(request, "website.team_member.created", member, {"after": snapshot(member)})
            messages.success(request, "عضو تیم با موفقیت اضافه شد.")
            return redirect("dashboard:team_list")
    else:
        form = TeamMemberForm()
    return render(
        request, "dashboard/website/team_form.html", {"form": form, "title": "عضو جدید"}
    )


@login_required
@website_manager_required
def team_edit(request, pk):
    member = get_object_or_404(TeamMember, pk=pk)
    if request.method == "POST":
        before = snapshot(member)
        form = TeamMemberForm(request.POST, request.FILES, instance=member)
        if form.is_valid():
            member = form.save()
            log_action(request, "website.team_member.updated", member, changed_fields(before, snapshot(member)))
            messages.success(request, "عضو تیم با موفقیت ویرایش شد.")
            return redirect("dashboard:team_list")
    else:
        form = TeamMemberForm(instance=member)
    return render(
        request,
        "dashboard/website/team_form.html",
        {"form": form, "title": "ویرایش عضو تیم"},
    )


@login_required
@website_manager_required
def team_delete(request, pk):
    member = get_object_or_404(TeamMember, pk=pk)
    if request.method == "POST":
        log_action(request, "website.team_member.deleted", member, {"before": snapshot(member)})
        member.delete()
        messages.success(request, "عضو تیم با موفقیت حذف شد.")
        return redirect("dashboard:team_list")
    return render(
        request, "dashboard/website/team_confirm_delete.html", {"member": member}
    )


from website.models import (
    SiteSetting,
    ContactUs,
    Newsletter,
    Career,
    TeamMember,
    Service,
)


@login_required
@website_manager_required
def service_list(request):
    services = Service.objects.all()
    return render(
        request, "dashboard/website/service_list.html", {"services": services}
    )


@login_required
@website_manager_required
def service_create(request):
    if request.method == "POST":
        form = ServiceForm(request.POST, request.FILES)
        if form.is_valid():
            service = form.save()
            log_action(request, "website.service.created", service, {"after": snapshot(service)})
            messages.success(request, "سرویس با موفقیت اضافه شد.")
            return redirect("dashboard:service_list")
    else:
        form = ServiceForm()
    return render(
        request,
        "dashboard/website/service_form.html",
        {"form": form, "title": "سرویس جدید"},
    )


@login_required
@website_manager_required
def service_edit(request, pk):
    service = get_object_or_404(Service, pk=pk)
    if request.method == "POST":
        if request.POST.get("remove_image") == "image":
            if service.image:
                before = snapshot(service)
                service.image.delete(save=False)
                service.image = None
                service.save(update_fields=["image"])
                log_action(
                    request,
                    "website.service.image_removed",
                    service,
                    {"changes": changed_fields(before, snapshot(service))},
                )
                messages.success(request, "\u062a\u0635\u0648\u06cc\u0631 \u0633\u0631\u0648\u06cc\u0633 \u0628\u0627 \u0645\u0648\u0641\u0642\u06cc\u062a \u062d\u0630\u0641 \u0634\u062f.")
            return redirect("dashboard:service_edit", pk=service.pk)

        before = snapshot(service)
        form = ServiceForm(request.POST, request.FILES, instance=service)
        if form.is_valid():
            service = form.save()
            log_action(request, "website.service.updated", service, changed_fields(before, snapshot(service)))
            messages.success(request, "سرویس با موفقیت ویرایش شد.")
            return redirect("dashboard:service_list")
    else:
        form = ServiceForm(instance=service)
    return render(
        request,
        "dashboard/website/service_form.html",
        {"form": form, "title": "ویرایش سرویس"},
    )


@login_required
@website_manager_required
def service_delete(request, pk):
    service = get_object_or_404(Service, pk=pk)
    if request.method == "POST":
        log_action(request, "website.service.deleted", service, {"before": snapshot(service)})
        service.delete()
        messages.success(request, "سرویس با موفقیت حذف شد.")
        return redirect("dashboard:service_list")
    return render(
        request, "dashboard/website/service_confirm_delete.html", {"service": service}
    )


@login_required
@website_manager_required
def customer_list(request):
    customers = CustomerSatisfaction.objects.all()
    return render(
        request, "dashboard/website/customer_list.html", {"customers": customers}
    )


@login_required
@website_manager_required
def customer_create(request):
    if request.method == "POST":
        form = CustomerSatisfactionForm(request.POST, request.FILES)
        if form.is_valid():
            customer = form.save()
            log_action(request, "website.customer_review.created", customer, {"after": snapshot(customer)})
            messages.success(request, "نظر مشتری با موفقیت اضافه شد.")
            return redirect("dashboard:customer_list")
    else:
        form = CustomerSatisfactionForm()
    return render(
        request,
        "dashboard/website/customer_form.html",
        {"form": form, "title": "نظر جدید"},
    )


@login_required
@website_manager_required
def customer_edit(request, pk):
    customer = get_object_or_404(CustomerSatisfaction, pk=pk)
    if request.method == "POST":
        before = snapshot(customer)
        form = CustomerSatisfactionForm(request.POST, request.FILES, instance=customer)
        if form.is_valid():
            customer = form.save()
            log_action(request, "website.customer_review.updated", customer, changed_fields(before, snapshot(customer)))
            messages.success(request, "نظر مشتری با موفقیت ویرایش شد.")
            return redirect("dashboard:customer_list")
    else:
        form = CustomerSatisfactionForm(instance=customer)
    return render(
        request,
        "dashboard/website/customer_form.html",
        {"form": form, "title": "ویرایش نظر مشتری"},
    )


@login_required
@website_manager_required
def customer_delete(request, pk):
    customer = get_object_or_404(CustomerSatisfaction, pk=pk)
    if request.method == "POST":
        log_action(request, "website.customer_review.deleted", customer, {"before": snapshot(customer)})
        customer.delete()
        messages.success(request, "نظر مشتری با موفقیت حذف شد.")
        return redirect("dashboard:customer_list")
    return render(
        request,
        "dashboard/website/customer_confirm_delete.html",
        {"customer": customer},
    )


@login_required
@messages_manager_required
def contact_list(request):
    contacts = ContactUs.objects.select_related("assigned_to")
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    assigned_to = request.GET.get("assigned_to", "")
    if query:
        contacts = contacts.filter(Q(name__icontains=query) | Q(phone__icontains=query) | Q(subject__icontains=query))
    if status in ContactUs.Status.values:
        contacts = contacts.filter(status=status)
    if assigned_to.isdigit():
        contacts = contacts.filter(assigned_to_id=assigned_to)
    return render(request, "dashboard/website/contact_list.html", {
        "contacts": contacts,
        "statuses": ContactUs.Status.choices,
        "staff_users": User.objects.filter(is_staff=True, is_active=True),
        "selected_status": status,
        "selected_assigned_to": assigned_to,
        "query": query,
    })


@login_required
@messages_manager_required
def contact_detail(request, pk):
    contact = get_object_or_404(ContactUs.objects.select_related("assigned_to"), pk=pk)
    if request.method == "POST":
        before = snapshot(contact)
        form = ContactManagementForm(request.POST, instance=contact)
        if form.is_valid():
            contact = form.save()
            log_action(request, "messages.contact.updated", contact, changed_fields(before, snapshot(contact)))
            messages.success(request, "وضعیت پیام با موفقیت به‌روزرسانی شد.")
            return redirect("dashboard:contact_list")
    else:
        form = ContactManagementForm(instance=contact)
    return render(request, "dashboard/website/contact_detail.html", {"contact": contact, "form": form})


@login_required
@messages_manager_required
def contact_delete(request, pk):
    contact = get_object_or_404(ContactUs, pk=pk)
    if request.method == "POST":
        log_action(request, "messages.contact.deleted", contact, {"before": snapshot(contact)})
        contact.delete()
        messages.success(request, "پیام با موفقیت حذف شد.")
        return redirect("dashboard:contact_list")
    return render(request, "dashboard/website/contact_confirm_delete.html", {"contact": contact})


@login_required
@messages_manager_required
def newsletter_list(request):
    newsletters = Newsletter.objects.all()
    query = request.GET.get("q", "").strip()
    activity = request.GET.get("activity", "")
    if query:
        newsletters = newsletters.filter(email__icontains=query)
    if activity == "active":
        newsletters = newsletters.filter(is_active=True)
    elif activity == "inactive":
        newsletters = newsletters.filter(is_active=False)
    return render(request, "dashboard/website/newsletter_list.html", {
        "newsletters": newsletters,
        "query": query,
        "selected_activity": activity,
    })


@login_required
@messages_manager_required
def newsletter_export(request):
    newsletters = Newsletter.objects.all()
    query = request.GET.get("q", "").strip()
    activity = request.GET.get("activity", "")
    if query:
        newsletters = newsletters.filter(email__icontains=query)
    if activity == "active":
        newsletters = newsletters.filter(is_active=True)
    elif activity == "inactive":
        newsletters = newsletters.filter(is_active=False)

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="newsletter-members.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["ایمیل", "وضعیت", "تاریخ عضویت", "تاریخ لغو عضویت"])
    for newsletter in newsletters:
        writer.writerow([
            newsletter.email,
            "فعال" if newsletter.is_active else "لغوشده",
            newsletter.created_at.strftime("%Y-%m-%d %H:%M"),
            newsletter.unsubscribed_at.strftime("%Y-%m-%d %H:%M") if newsletter.unsubscribed_at else "",
        ])
    return response


@login_required
@messages_manager_required
@require_POST
def newsletter_toggle(request, pk):
    newsletter = get_object_or_404(Newsletter, pk=pk)
    before = snapshot(newsletter)
    newsletter.is_active = not newsletter.is_active
    newsletter.unsubscribed_at = None if newsletter.is_active else timezone.now()
    newsletter.save(update_fields=["is_active", "unsubscribed_at"])
    log_action(request, "messages.newsletter.activated" if newsletter.is_active else "messages.newsletter.deactivated", newsletter, changed_fields(before, snapshot(newsletter)))
    messages.success(request, "وضعیت عضویت خبرنامه به‌روزرسانی شد.")
    next_url = request.POST.get("next", "")
    if next_url and url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(next_url)
    return redirect("dashboard:newsletter_list")


@login_required
@messages_manager_required
def newsletter_delete(request, pk):
    newsletter = get_object_or_404(Newsletter, pk=pk)
    if request.method == "POST":
        log_action(request, "messages.newsletter.deleted", newsletter, {"before": snapshot(newsletter)})
        newsletter.delete()
        messages.success(request, "عضو خبرنامه با موفقیت حذف شد.")
        return redirect("dashboard:newsletter_list")
    return render(request, "dashboard/website/newsletter_confirm_delete.html", {"newsletter": newsletter})


@login_required
@messages_manager_required
def career_list(request):
    careers = Career.objects.select_related("assigned_to")
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "")
    assigned_to = request.GET.get("assigned_to", "")
    if query:
        careers = careers.filter(Q(name__icontains=query) | Q(last_name__icontains=query) | Q(email__icontains=query))
    if status in Career.Status.values:
        careers = careers.filter(status=status)
    if assigned_to.isdigit():
        careers = careers.filter(assigned_to_id=assigned_to)
    return render(request, "dashboard/website/career_list.html", {
        "careers": careers,
        "statuses": Career.Status.choices,
        "staff_users": User.objects.filter(is_staff=True, is_active=True),
        "selected_status": status,
        "selected_assigned_to": assigned_to,
        "query": query,
    })


@login_required
@messages_manager_required
def career_detail(request, pk):
    career = get_object_or_404(Career.objects.select_related("assigned_to"), pk=pk)
    if request.method == "POST":
        before = snapshot(career)
        form = CareerManagementForm(request.POST, instance=career)
        if form.is_valid():
            career = form.save()
            log_action(request, "messages.career.updated", career, changed_fields(before, snapshot(career)))
            messages.success(request, "وضعیت درخواست همکاری با موفقیت به‌روزرسانی شد.")
            return redirect("dashboard:career_list")
    else:
        form = CareerManagementForm(instance=career)
    return render(request, "dashboard/website/career_detail.html", {"career": career, "form": form})


@login_required
@messages_manager_required
def career_delete(request, pk):
    career = get_object_or_404(Career, pk=pk)
    if request.method == "POST":
        log_action(request, "messages.career.deleted", career, {"before": snapshot(career)})
        career.delete()
        messages.success(request, "درخواست همکاری با موفقیت حذف شد.")
        return redirect("dashboard:career_list")
    return render(request, "dashboard/website/career_confirm_delete.html", {"career": career})

def _user_snapshot(user):
    data = snapshot(user)
    data.pop("password", None)
    data["groups"] = list(user.groups.order_by("name").values_list("name", flat=True))
    return data


def _can_manage_target_user(request, user):
    if user.is_superuser and not request.user.is_superuser:
        raise PermissionDenied("Only a superuser can manage another superuser.")


@login_required
@users_manager_required
def user_list(request):
    users = User.objects.prefetch_related("groups").order_by("-date_joined")
    query = request.GET.get("q", "").strip()
    activity = request.GET.get("activity", "")
    if query:
        users = users.filter(
            Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(email__icontains=query)
        )
    if activity == "active":
        users = users.filter(is_active=True)
    elif activity == "inactive":
        users = users.filter(is_active=False)
    role_labels = {menu["group"]: menu["label"] for menu in DASHBOARD_MENUS}
    users = list(users)
    for user in users:
        user.role_labels = [role_labels.get(name, name) for name in user.groups.values_list("name", flat=True)]
    return render(request, "dashboard/users/user_list.html", {
        "users": users,
        "query": query,
        "selected_activity": activity,
    })


@login_required
@users_manager_required
def user_create(request):
    if request.method == "POST":
        form = UserCreateForm(request.POST)
        if form.is_valid():
            user = form.save()
            log_action(request, "users.user.created", user, {"after": _user_snapshot(user)})
            messages.success(request, "کاربر با موفقیت ایجاد شد.")
            return redirect("dashboard:user_list")
    else:
        form = UserCreateForm()
    return render(request, "dashboard/users/user_form.html", {"form": form, "title": "کاربر جدید"})


@login_required
@users_manager_required
def user_edit(request, pk):
    user = get_object_or_404(User, pk=pk)
    _can_manage_target_user(request, user)
    if request.method == "POST":
        before = _user_snapshot(user)
        form = UserEditForm(request.POST, instance=user)
        if form.is_valid():
            user = form.save()
            log_action(request, "users.user.updated", user, changed_fields(before, _user_snapshot(user)))
            messages.success(request, "کاربر با موفقیت ویرایش شد.")
            return redirect("dashboard:user_list")
    else:
        form = UserEditForm(instance=user)
    return render(request, "dashboard/users/user_form.html", {"form": form, "title": "ویرایش کاربر"})


@login_required
@users_manager_required
def user_password_reset(request, pk):
    user = get_object_or_404(User, pk=pk)
    _can_manage_target_user(request, user)
    if request.method == "POST":
        form = UserPasswordResetForm(user, request.POST)
        if form.is_valid():
            form.save()
            log_action(request, "users.user.password_reset", user, {"fields": ["password"]})
            messages.success(request, "رمز عبور کاربر با موفقیت تغییر کرد.")
            return redirect("dashboard:user_list")
    else:
        form = UserPasswordResetForm(user)
    return render(request, "dashboard/users/user_password_reset.html", {"form": form, "managed_user": user})


@login_required
@users_manager_required
def user_delete(request, pk):
    user = get_object_or_404(User, pk=pk)
    _can_manage_target_user(request, user)
    if user == request.user:
        messages.error(request, "نمی‌توانید حساب خودتان را حذف کنید.")
        return redirect("dashboard:user_list")
    if user.is_superuser and User.objects.filter(is_superuser=True).count() <= 1:
        messages.error(request, "آخرین ادمین کل قابل حذف نیست.")
        return redirect("dashboard:user_list")
    if request.method == "POST":
        log_action(request, "users.user.deleted", user, {"before": _user_snapshot(user)})
        user.delete()
        messages.success(request, "کاربر با موفقیت حذف شد.")
        return redirect("dashboard:user_list")
    return render(request, "dashboard/users/user_confirm_delete.html", {"user": user})


@login_required
@users_manager_required
def group_list(request):
    for menu in DASHBOARD_MENUS:
        Group.objects.get_or_create(name=menu["group"])
    role_labels = {menu["group"]: menu["label"] for menu in DASHBOARD_MENUS}
    groups = list(Group.objects.prefetch_related("user_set").order_by("name"))
    for group in groups:
        group.display_name = role_labels.get(group.name, group.name)
        group.is_system_role = group.name in role_labels
    return render(request, "dashboard/users/group_list.html", {"groups": groups})


@login_required
@users_manager_required
def group_create(request):
    if request.method == "POST":
        name = request.POST.get("name", "").strip()
        if not name:
            messages.error(request, "نام نقش را وارد کنید.")
        elif Group.objects.filter(name=name).exists():
            messages.error(request, "این نقش از قبل وجود دارد.")
        else:
            group = Group.objects.create(name=name)
            log_action(request, "users.group.created", group, {"after": snapshot(group)})
            messages.success(request, "نقش با موفقیت ایجاد شد.")
            return redirect("dashboard:group_list")
    return render(request, "dashboard/users/group_form.html", {"title": "نقش جدید"})


@login_required
@users_manager_required
def group_delete(request, pk):
    group = get_object_or_404(Group, pk=pk)
    protected_group_names = {menu["group"] for menu in DASHBOARD_MENUS}
    if group.name in protected_group_names:
        messages.error(request, "نقش‌های سیستمی پنل قابل حذف نیستند.")
        return redirect("dashboard:group_list")
    if request.method == "POST":
        log_action(request, "users.group.deleted", group, {"before": snapshot(group)})
        group.delete()
        messages.success(request, "نقش با موفقیت حذف شد.")
        return redirect("dashboard:group_list")
    return render(request, "dashboard/users/group_confirm_delete.html", {"group": group})

def dashboard_login(request):
    if request.user.is_authenticated:
        return redirect("dashboard:index")
    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")
        user = authenticate(request, username=username, password=password)
        if user is not None:
            if user.is_staff or user.is_superuser:
                login(request, user)
                return redirect("dashboard:index")
            else:
                messages.error(request, "شما دسترسی به پنل مدیریت ندارید.")
        else:
            messages.error(request, "نام کاربری یا رمز عبور اشتباه است.")
    return render(request, "dashboard/auth/login.html")


def dashboard_logout(request):
    logout(request)
    return redirect("dashboard:login")


# آمار سایت
@login_required
@website_manager_required
def counter_view(request):
    counter = Counter.objects.first()
    before = snapshot(counter) if counter else {}
    if request.method == "POST":
        form = CounterForm(request.POST, instance=counter)
        if form.is_valid():
            counter = form.save()
            action = "website.counter.created" if not before else "website.counter.updated"
            changes = {"after": snapshot(counter)} if not before else changed_fields(before, snapshot(counter))
            log_action(request, action, counter, changes)
            messages.success(request, "آمار سایت با موفقیت ذخیره شد.")
            return redirect("dashboard:counter")
    else:
        form = CounterForm(instance=counter)
    return render(request, "dashboard/website/counter.html", {"form": form})


# درباره ما
@login_required
@website_manager_required
def aboutus_list(request):
    items = AboutUs.objects.all()
    return render(request, "dashboard/website/aboutus_list.html", {"items": items})


@login_required
@website_manager_required
def aboutus_create(request):
    if request.method == "POST":
        form = AboutUsForm(request.POST)
        if form.is_valid():
            item = form.save()
            log_action(request, "website.about_us.created", item, {"after": snapshot(item)})
            messages.success(request, "بخش درباره ما با موفقیت اضافه شد.")
            return redirect("dashboard:aboutus_list")
    else:
        form = AboutUsForm()
    return render(
        request,
        "dashboard/website/aboutus_form.html",
        {"form": form, "title": "بخش جدید درباره ما"},
    )


@login_required
@website_manager_required
def aboutus_edit(request, pk):
    item = get_object_or_404(AboutUs, pk=pk)
    if request.method == "POST":
        before = snapshot(item)
        form = AboutUsForm(request.POST, instance=item)
        if form.is_valid():
            item = form.save()
            log_action(request, "website.about_us.updated", item, changed_fields(before, snapshot(item)))
            messages.success(request, "بخش درباره ما با موفقیت ویرایش شد.")
            return redirect("dashboard:aboutus_list")
    else:
        form = AboutUsForm(instance=item)
    return render(
        request,
        "dashboard/website/aboutus_form.html",
        {"form": form, "title": "ویرایش درباره ما"},
    )


@login_required
@website_manager_required
def aboutus_delete(request, pk):
    item = get_object_or_404(AboutUs, pk=pk)
    if request.method == "POST":
        log_action(request, "website.about_us.deleted", item, {"before": snapshot(item)})
        item.delete()
        messages.success(request, "بخش درباره ما با موفقیت حذف شد.")
        return redirect("dashboard:aboutus_list")
    return render(
        request, "dashboard/website/aboutus_confirm_delete.html", {"item": item}
    )


# نقاط عطف
@login_required
@website_manager_required
def milestone_list(request):
    items = Milestone.objects.all()
    return render(request, "dashboard/website/milestone_list.html", {"items": items})


@login_required
@website_manager_required
def milestone_create(request):
    if request.method == "POST":
        form = MilestoneForm(request.POST)
        if form.is_valid():
            item = form.save()
            log_action(request, "website.milestone.created", item, {"after": snapshot(item)})
            messages.success(request, "نقطه عطف با موفقیت اضافه شد.")
            return redirect("dashboard:milestone_list")
    else:
        form = MilestoneForm()
    return render(
        request,
        "dashboard/website/milestone_form.html",
        {"form": form, "title": "نقطه عطف جدید"},
    )


@login_required
@website_manager_required
def milestone_edit(request, pk):
    item = get_object_or_404(Milestone, pk=pk)
    if request.method == "POST":
        before = snapshot(item)
        form = MilestoneForm(request.POST, instance=item)
        if form.is_valid():
            item = form.save()
            log_action(request, "website.milestone.updated", item, changed_fields(before, snapshot(item)))
            messages.success(request, "نقطه عطف با موفقیت ویرایش شد.")
            return redirect("dashboard:milestone_list")
    else:
        form = MilestoneForm(instance=item)
    return render(
        request,
        "dashboard/website/milestone_form.html",
        {"form": form, "title": "ویرایش نقطه عطف"},
    )


@login_required
@website_manager_required
def milestone_delete(request, pk):
    item = get_object_or_404(Milestone, pk=pk)
    if request.method == "POST":
        log_action(request, "website.milestone.deleted", item, {"before": snapshot(item)})
        item.delete()
        messages.success(request, "نقطه عطف با موفقیت حذف شد.")
        return redirect("dashboard:milestone_list")
    return render(
        request, "dashboard/website/milestone_confirm_delete.html", {"item": item}
    )


# دلایل پیوستن
@login_required
@website_manager_required
def whyjoinus_list(request):
    items = WhyJoinUs.objects.all()
    return render(request, "dashboard/website/whyjoinus_list.html", {"items": items})


@login_required
@website_manager_required
def whyjoinus_create(request):
    if request.method == "POST":
        form = WhyJoinUsForm(request.POST)
        if form.is_valid():
            item = form.save()
            log_action(request, "website.why_join_us.created", item, {"after": snapshot(item)})
            messages.success(request, "دلیل پیوستن با موفقیت اضافه شد.")
            return redirect("dashboard:whyjoinus_list")
    else:
        form = WhyJoinUsForm()
    return render(
        request,
        "dashboard/website/whyjoinus_form.html",
        {"form": form, "title": "دلیل جدید"},
    )


@login_required
@website_manager_required
def whyjoinus_edit(request, pk):
    item = get_object_or_404(WhyJoinUs, pk=pk)
    if request.method == "POST":
        before = snapshot(item)
        form = WhyJoinUsForm(request.POST, instance=item)
        if form.is_valid():
            item = form.save()
            log_action(request, "website.why_join_us.updated", item, changed_fields(before, snapshot(item)))
            messages.success(request, "دلیل پیوستن با موفقیت ویرایش شد.")
            return redirect("dashboard:whyjoinus_list")
    else:
        form = WhyJoinUsForm(instance=item)
    return render(
        request,
        "dashboard/website/whyjoinus_form.html",
        {"form": form, "title": "ویرایش دلیل پیوستن"},
    )


@login_required
@website_manager_required
def whyjoinus_delete(request, pk):
    item = get_object_or_404(WhyJoinUs, pk=pk)
    if request.method == "POST":
        log_action(request, "website.why_join_us.deleted", item, {"before": snapshot(item)})
        item.delete()
        messages.success(request, "دلیل پیوستن با موفقیت حذف شد.")
        return redirect("dashboard:whyjoinus_list")
    return render(
        request, "dashboard/website/whyjoinus_confirm_delete.html", {"item": item}
    )


@login_required
@blog_manager_required
def comment_list(request):
    comments = Comment.objects.select_related("post").order_by("-created_at")
    return render(request, "dashboard/blog/comment_list.html", {"comments": comments})


@login_required
@blog_manager_required
@require_POST
def comment_approve(request, pk):
    comment = get_object_or_404(Comment, pk=pk)
    before = snapshot(comment)
    comment.status = "approved"
    comment.save(update_fields=["status"])
    log_action(request, "blog.comment.approved", comment, changed_fields(before, snapshot(comment)))
    messages.success(request, "دیدگاه تایید شد.")
    return redirect("dashboard:comment_list")


@login_required
@blog_manager_required
@require_POST
def comment_reject(request, pk):
    comment = get_object_or_404(Comment, pk=pk)
    before = snapshot(comment)
    comment.status = "rejected"
    comment.save(update_fields=["status"])
    log_action(request, "blog.comment.rejected", comment, changed_fields(before, snapshot(comment)))
    messages.success(request, "دیدگاه رد شد.")
    return redirect("dashboard:comment_list")


@login_required
@blog_manager_required
def comment_delete(request, pk):
    comment = get_object_or_404(Comment, pk=pk)
    if request.method == "POST":
        log_action(request, "blog.comment.deleted", comment, {"before": snapshot(comment)})
        comment.delete()
        messages.success(request, "دیدگاه حذف شد.")
        return redirect("dashboard:comment_list")
    return render(
        request, "dashboard/blog/comment_confirm_delete.html", {"comment": comment}
    )

