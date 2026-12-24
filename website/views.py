from django.shortcuts import render, redirect, get_object_or_404
from django.http import HttpResponse
from django.utils.safestring import mark_safe
from .forms import NewsletterForm
import re
from website.models import (
    AboutUs,
    Milestone,
    Service,
    WhyJoinUs,
    Counter,
    CustomerSatisfaction,
    TeamMember,
    Newsletter,
)
import html

from django.utils.text import slugify

from django.contrib import messages
from website.forms import ContactUsForm, CareerForm

from blog.models import Post  # ایمپورت مدل پست از اپ بلاگ

# Create your views here.
icons = [
    "fas fa-handshake",
    "fas fa-lightbulb",
    "fas fa-check-circle",
    "fas fa-chart-line",
    "fas fa-users",
    "fas fa-star",
]
flaticon_icons = ["flaticon-development", "flaticon-result", "flaticon-team"]


# ترکیب آیتم‌ها و آیکون‌ها با zip


def index_view(request):
    site_counter = Counter.objects.first()
    services = Service.objects.all()[:3]
    latest_posts = Post.objects.visible_to_visitors().order_by("-publish")[:2]
    featured_member = TeamMember.objects.first()

    if request.method == "POST":
        contact_form = ContactUsForm(request.POST)
        if contact_form.is_valid():
            contact_form.save()
            messages.success(request, "درخواست شما ثبت شد؛ به‌زودی با شما تماس می‌گیریم.")
            return redirect("index")
    else:
        contact_form = ContactUsForm()

    return render(request, "website/index.html", {
        "site_counter": site_counter,
        "site_services": services,
        "posts": latest_posts,
        "reviews": CustomerSatisfaction.objects.all(),
        "featured_member": featured_member,
        "contact_form": contact_form,
    })

def about_view(request):
    # داده های مربوز به about
    about_items = AboutUs.objects.all()[:6]  # حداکثر ۶ رکورد
    for item in about_items:
        unescaped_body = html.unescape(item.body)
        # سپس به جنگو می‌گوییم که این رشته امن است
        item.body = mark_safe(
            unescaped_body
        )  # محتوای HTML را به عنوان امن علامت گذاری می‌کند
    icons = [
        "fas fa-handshake",
        "fas fa-lightbulb",
        "fas fa-check-circle",
        "fas fa-chart-line",
        "fas fa-users",
        "fas fa-star",
    ]

    # ترکیب آیتم‌ها و آیکون‌ها با zip
    items_with_icons = zip(about_items, icons)
    # داده های مربوز به نقاط عطف شرکت
    milestone_items = Milestone.objects.all()

    return render(
        request,
        "website/about.html",
        {"about_items": items_with_icons, "milestone_items": milestone_items},
    )


def services_view(request):
    services_items = Service.objects.all()[:6]
    for s in services_items:
        if not s.slug:
            s.slug = slugify(s.title, allow_unicode=True)
            s.save()  # حداکثر ۶ رکورد
    for item in services_items:
        unescaped_body = html.unescape(item.body)
        # سپس به جنگو می‌گوییم که این رشته امن است
        item.body = mark_safe(
            unescaped_body
        )  # محتوای HTML را به عنوان امن علامت گذاری می‌کند
        unescaped_desc = html.unescape(item.desc)
        # سپس به جنگو می‌گوییم که این رشته امن است
        item.desc = mark_safe(
            unescaped_desc
        )  # محتوای HTML را به عنوان امن علامت گذاری می‌کند

    icons = [
        "fas fa-handshake",
        "fas fa-lightbulb",
        "fas fa-check-circle",
        "fas fa-chart-line",
        "fas fa-users",
        "fas fa-star",
    ]

    # ترکیب آیتم‌ها و آیکون‌ها با zip
    items_with_icons = zip(services_items, icons)
    # داده های مربوز به نقاط عطف شرکت
    return render(
        request,
        "website/services.html",
        {"services_items": items_with_icons},
    )


def service_detail_view(request, pk):
    service = get_object_or_404(Service, pk=pk)  # یا slug=slug
    all_services = Service.objects.all()  # برای سایدبار

    unescaped_body = html.unescape(service.body)
    # سپس به جنگو می‌گوییم که این رشته امن است
    service.body = mark_safe(
        unescaped_body
    )  # محتوای HTML را به عنوان امن علامت گذاری می‌کند

    return render(
        request,
        "website/service_detail.html",
        {
            "service": service,
            "all_services": all_services,
        },
    )


def contact_us_view(request):
    if request.method == "POST":
        form = ContactUsForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(
                request, "پیام شما با موفقیت ارسال شد. با تشکر از تماس شما."
            )
            return redirect("contact_us")
        else:
            messages.error(request, "لطفاً اطلاعات را به درستی وارد کنید.")
    else:
        form = ContactUsForm()

    return render(request, "website/contact.html", {"form": form})


def career_view(request):
    # دریافت تمام دلایل پیوستن (مرتب شده بر اساس order)
    why_join_us_items = WhyJoinUs.objects.all()

    icons = [
        "fas fa-handshake",
        "fas fa-lightbulb",
        "fas fa-check-circle",
        "fas fa-chart-line",
        "fas fa-users",
        "fas fa-star",
    ]
    items_with_icons_join = zip(why_join_us_items, icons)
    if request.method == "POST":
        form = CareerForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            messages.success(
                request, "درخواست شما با موفقیت ثبت شد. با تشکر از علاقه‌مندی شما."
            )
            return redirect("career")
        else:
            messages.error(
                request,
                "لطفاً اطلاعات را به درستی وارد کنید. فرمت فایل باید PDF، DOC یا DOCX باشد.",
            )
    else:
        form = CareerForm()

    return render(
        request,
        "website/career.html",
        {
            "why_join_us_items": items_with_icons_join,
            "form": form,
        },
    )


def newsletter_subscribe(request):
    if request.method == "POST":
        form = NewsletterForm(request.POST)
        if form.is_valid():
            # جلوگیری از ثبت تکراری
            email = form.cleaned_data["email"]
            existing_subscription = Newsletter.objects.filter(email=email).first()
            if existing_subscription and existing_subscription.is_active:
                messages.error(request, "این ایمیل قبلاً در خبرنامه ثبت شده است.")
            elif existing_subscription:
                existing_subscription.is_active = True
                existing_subscription.unsubscribed_at = None
                existing_subscription.save(update_fields=["is_active", "unsubscribed_at"])
                messages.success(request, "عضویت شما در خبرنامه دوباره فعال شد.")
            else:
                newsletter = form.save(commit=False)
                # دریافت IP کاربر
                x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
                if x_forwarded_for:
                    ip = x_forwarded_for.split(",")[0]
                else:
                    ip = request.META.get("REMOTE_ADDR")
                newsletter.ip = ip
                # دریافت اطلاعات مرورگر (User-Agent)
                newsletter.browser = request.META.get("HTTP_USER_AGENT", "")[
                    :200
                ]  # محدودیت کاراکتر
                newsletter.save()
                messages.success(
                    request, "با تشکر! ایمیل شما با موفقیت در خبرنامه ثبت شد."
                )
        else:
            messages.error(request, "لطفاً یک ایمیل معتبر وارد کنید.")
    else:
        messages.error(request, "درخواست نامعتبر.")
    return redirect(request.META.get("HTTP_REFERER", "/"))
