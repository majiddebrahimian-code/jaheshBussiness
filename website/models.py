from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django_summernote.fields import SummernoteTextField

# Create your models here.


class SiteSetting(models.Model):
    """مدل تنظیمات سراسری سایت (فقط یک رکورد)"""

    # هدر و اسلایدر
    hero_title = models.CharField(
        max_length=200, verbose_name="عنوان اصلی اسلایدر", blank=True
    )
    hero_subject = models.CharField(
        max_length=200, verbose_name="زیرعنوان اسلایدر", blank=True
    )
    hero_descr = models.TextField(verbose_name="توضیحات اسلایدر", blank=True)
    hero_pic = models.ImageField(
        upload_to="hero_pics/", verbose_name="تصویر اسلایدر", blank=True, null=True
    )
    # بخش ویدیوی معرفی
    video_intro_title = models.CharField(
        max_length=200, verbose_name="عنوان ویدیوی معرفی", blank=True
    )

    video_intro_body = SummernoteTextField(verbose_name="متن ویدیوی معرفی")
    video_intro_link = models.URLField(
        verbose_name="لینک ویدیو (یوتیوب/آپارات)", blank=True, null=True
    )

    # بخش CTA (فراخوان به اقدام)
    cta_title = models.CharField(max_length=200, verbose_name="عنوان CTA", blank=True)
    cta_body = models.TextField(verbose_name="متن CTA", blank=True)

    # فوتر
    footer_phone = models.CharField(
        max_length=50, verbose_name="شماره تماس فوتر", blank=True
    )
    footer_email = models.EmailField(verbose_name="ایمیل فوتر", blank=True)
    footer_address = models.CharField(
        max_length=300, verbose_name="آدرس فوتر", blank=True
    )
    footer_copyright = models.CharField(
        max_length=200, verbose_name="متن کپی‌رایت فوتر", blank=True
    )
    website_favicon = models.ImageField(
        upload_to="favicon/", blank=True, null=True, verbose_name="آیکون مرورگر"
    )
    website_logo = models.ImageField(
        upload_to="logo/", blank=True, null=True, verbose_name="لوگوی سایت"
    )
    website_loading_pic = models.ImageField(
        upload_to="loading/", blank=True, null=True, verbose_name="تصویر لودینگ"
    )
    about_us_pic = models.ImageField(
        upload_to="about/", blank=True, null=True, verbose_name="تصویر صفحه درباره ما"
    )
    services_pic = models.ImageField(
        upload_to="services/", blank=True, null=True, verbose_name="تصویر صفحه خدمات"
    )
    blog_pic = models.ImageField(
        upload_to="blog/", blank=True, null=True, verbose_name="تصویر صفحه وبلاگ"
    )
    contact_us_pic = models.ImageField(
        upload_to="contact/", blank=True, null=True, verbose_name="تصویر صفحه تماس"
    )
    career_pic = models.ImageField(
        upload_to="career/", blank=True, null=True, verbose_name="تصویر صفحه کاریابی"
    )
    instagram_link = models.URLField(
        blank=True, null=True, verbose_name="لینک اینستاگرام"
    )
    linkedin_link = models.URLField(
        blank=True, null=True, verbose_name="لینک لینکدین"
    )  # نام را اصلاح کردم
    x_username = models.CharField(
        max_length=15,
        blank=True,
        default="",
        verbose_name="نام کاربری X  ",
        help_text="مثال: maedeh_raheb"
    )
    site_title = models.CharField(
        max_length=200, blank=True, verbose_name="عنوان سایت (SEO)"
    )
    site_descr = models.CharField(
        max_length=255, blank=True, verbose_name="توضیحات سایت (SEO)"
    )
    working_hours = models.CharField(
        max_length=200, blank=True, verbose_name="ساعات کاری"
    )

    home_case_kicker = models.CharField(max_length=120, blank=True, verbose_name="زیرعنوان بخش مسیر رشد")
    home_case_title = models.CharField(max_length=220, blank=True, verbose_name="عنوان بخش مسیر رشد")
    home_case_body = models.TextField(blank=True, verbose_name="توضیحات بخش مسیر رشد")
    home_case_item_one = models.CharField(max_length=220, blank=True, verbose_name="مورد اول مسیر رشد")
    home_case_item_two = models.CharField(max_length=220, blank=True, verbose_name="مورد دوم مسیر رشد")
    home_case_item_three = models.CharField(max_length=220, blank=True, verbose_name="مورد سوم مسیر رشد")
    home_case_image = models.ImageField(upload_to="home_case/", blank=True, null=True, verbose_name="تصویر بخش مسیر رشد")
    home_case_button_text = models.CharField(max_length=100, blank=True, verbose_name="متن دکمه بخش مسیر رشد")

    public_background_color = models.CharField(max_length=7, default="#fbfaf7", validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", message="\u0631\u0646\u06af \u0628\u0627\u06cc\u062f \u0628\u0647 \u0635\u0648\u0631\u062a #RRGGBB \u0628\u0627\u0634\u062f.")], verbose_name="\u0631\u0646\u06af \u067e\u0633\u200c\u0632\u0645\u06cc\u0646\u0647 \u0633\u0627\u06cc\u062a")
    public_header_color = models.CharField(max_length=7, default="#062f48", validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", message="\u0631\u0646\u06af \u0628\u0627\u06cc\u062f \u0628\u0647 \u0635\u0648\u0631\u062a #RRGGBB \u0628\u0627\u0634\u062f.")], verbose_name="\u0631\u0646\u06af \u0647\u062f\u0631 \u0648 \u0641\u0648\u062a\u0631")
    public_primary_color = models.CharField(max_length=7, default="#ad2634", validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", message="\u0631\u0646\u06af \u0628\u0627\u06cc\u062f \u0628\u0647 \u0635\u0648\u0631\u062a #RRGGBB \u0628\u0627\u0634\u062f.")], verbose_name="\u0631\u0646\u06af \u062f\u06a9\u0645\u0647\u200c\u0647\u0627 \u0648 \u0641\u0631\u0627\u062e\u0648\u0627\u0646")
    public_accent_color = models.CharField(max_length=7, default="#d6a23e", validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", message="\u0631\u0646\u06af \u0628\u0627\u06cc\u062f \u0628\u0647 \u0635\u0648\u0631\u062a #RRGGBB \u0628\u0627\u0634\u062f.")], verbose_name="\u0631\u0646\u06af \u062a\u0623\u06a9\u06cc\u062f")
    public_text_color = models.CharField(max_length=7, default="#12384d", validators=[RegexValidator(r"^#[0-9A-Fa-f]{6}$", message="\u0631\u0646\u06af \u0628\u0627\u06cc\u062f \u0628\u0647 \u0635\u0648\u0631\u062a #RRGGBB \u0628\u0627\u0634\u062f.")], verbose_name="\u0631\u0646\u06af \u0645\u062a\u0646 \u0627\u0635\u0644\u06cc")

    class Meta:
        verbose_name = "تنظیمات سایت"
        verbose_name_plural = "تنظیمات سایت"

    def __str__(self):
        return "تنظیمات سراسری سایت"

    def save(self, *args, **kwargs):
        """اطمینان از اینکه فقط یک رکورد در دیتابیس وجود داشته باشد"""
        if not self.pk and SiteSetting.objects.exists():
            raise ValidationError(
                "تنها یک رکورد برای تنظیمات سایت می‌تواند وجود داشته باشد."
            )
        super().save(*args, **kwargs)


class Service(models.Model):
    """مدل سرویس‌های ارائه شده"""

    title = models.CharField(max_length=200, verbose_name="عنوان")
    desc = SummernoteTextField(verbose_name="توضیح کوتاه")
    body = SummernoteTextField(verbose_name="متن اصلی")
    image = models.ImageField(upload_to="services/", blank=True, null=True)
    # برای آدرس زیبا می‌توانید slug اضافه کنید
    slug = models.SlugField(max_length=200, unique=True, blank=True, null=True)

    class Meta:
        verbose_name = "سرویس"
        verbose_name_plural = "سرویس‌ها"
        ordering = [
            "id"
        ]  # ترتیب بر اساس id (می‌توانید به 'title' یا فیلد دلخواه دیگر تغییر دهید)

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.title, allow_unicode=True)
        super().save(*args, **kwargs)


class TeamMember(models.Model):
    """مدل اعضای تیم"""

    name = models.CharField(max_length=150, verbose_name="نام و نام خانوادگی")
    role = models.CharField(max_length=100, verbose_name="سمت/نقش")
    profile_pic = models.ImageField(
        upload_to="team_pics/", verbose_name="تصویر پروفایل", blank=True, null=True
    )
    biography = models.TextField(verbose_name="بیوگرافی", blank=True)

    class Meta:
        verbose_name = "عضو تیم"
        verbose_name_plural = "اعضای تیم"
        ordering = ["id"]

    def __str__(self):
        return self.name


class Counter(models.Model):
    """مدل آمارهای شمارنده صفحه اصلی (فقط یک رکورد)"""

    coffee = models.PositiveBigIntegerField(default=0, verbose_name="تعداد قهوه")
    customer = models.PositiveBigIntegerField(default=0, verbose_name="تعداد مشتریان")
    active = models.PositiveBigIntegerField(default=0, verbose_name="مشتریان فعال")
    project = models.PositiveBigIntegerField(
        default=0, verbose_name="پروژه‌های انجام شده"
    )

    class Meta:
        verbose_name = "آمار سایت"
        verbose_name_plural = "آمار سایت"

    def __str__(self):
        return "آمارهای شمارنده"

    def save(self, *args, **kwargs):
        """اطمینان از اینکه فقط یک رکورد در دیتابیس وجود داشته باشد"""
        if not self.pk and Counter.objects.exists():
            raise ValidationError(
                "تنها یک رکورد برای آمار سایت می‌تواند وجود داشته باشد."
            )
        super().save(*args, **kwargs)


class AboutUs(models.Model):
    title = models.CharField(max_length=200, verbose_name="عنوان")
    body = SummernoteTextField(verbose_name="متن اصلی")
    # فیلدهای اضافی در صورت نیاز (مثل تصویر، آیکون، ...) را خودتان اضافه کنید

    class Meta:
        verbose_name = "بخش درباره ما"
        verbose_name_plural = "بخش‌های درباره ما"
        ordering = ["id"]  # یا ['created_at'] اگر فیلد زمان دارید

    def __str__(self):
        return self.title


class Milestone(models.Model):
    """مدل نقاط عطف (دستاوردها/تاریخچه)"""

    year = models.PositiveSmallIntegerField(verbose_name="سال")
    title = models.CharField(max_length=200, verbose_name="عنوان")
    body = models.TextField(verbose_name="توضیحات")

    class Meta:
        verbose_name = "نقطه عطف"
        verbose_name_plural = "نقاط عطف"
        ordering = ["year"]  # مرتب‌سازی بر اساس سال

    def __str__(self):
        return f"{self.year} - {self.title}"


class ContactUs(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "جدید"
        IN_PROGRESS = "in_progress", "در حال رسیدگی"
        ANSWERED = "answered", "پاسخ‌داده‌شده"
        ARCHIVED = "archived", "بایگانی‌شده"
        SPAM = "spam", "هرزنامه"

    name = models.CharField(max_length=100, verbose_name="نام و نام خانوادگی")
    phone = models.CharField(max_length=11, verbose_name="موبایل", default="")
    subject = models.CharField(max_length=200, verbose_name="موضوع")
    body = models.TextField(verbose_name="متن پیام")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاریخ ارسال")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="آخرین تغییر")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.NEW, verbose_name="وضعیت"
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="assigned_contact_messages",
        verbose_name="مسئول رسیدگی",
    )
    internal_note = models.TextField(blank=True, verbose_name="یادداشت داخلی")

    class Meta:
        verbose_name = "پیام تماس"
        verbose_name_plural = "ارتباط با ما"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} - {self.subject}"


class WhyJoinUs(models.Model):
    title = models.CharField(max_length=200, verbose_name="عنوان")
    body = models.TextField(verbose_name="توضیحات")
    order = models.PositiveSmallIntegerField(default=0, verbose_name="ترتیب نمایش")

    class Meta:
        verbose_name = "دلیل پیوستن"
        verbose_name_plural = "دلایل پیوستن به تیم"
        ordering = ["order"]

    def __str__(self):
        return self.title


class Career(models.Model):
    class Status(models.TextChoices):
        NEW = "new", "جدید"
        REVIEWING = "reviewing", "در حال بررسی"
        INTERVIEW = "interview", "دعوت به مصاحبه"
        ACCEPTED = "accepted", "پذیرفته‌شده"
        REJECTED = "rejected", "ردشده"

    name = models.CharField(max_length=100, verbose_name="نام")
    last_name = models.CharField(max_length=100, verbose_name="نام خانوادگی")
    email = models.EmailField(verbose_name="ایمیل")
    phone = models.CharField(max_length=15, verbose_name="شماره تماس")
    linkedin_profile = models.URLField(
        blank=True, null=True, verbose_name="پروفایل لینکدین"
    )
    resume = models.FileField(upload_to="career_resumes/", verbose_name="رزومه")
    cover_letter = models.TextField(blank=True, null=True, verbose_name="نامه همراه")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاریخ ثبت")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="آخرین تغییر")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.NEW, verbose_name="وضعیت"
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="assigned_career_requests",
        verbose_name="مسئول رسیدگی",
    )
    internal_note = models.TextField(blank=True, verbose_name="یادداشت داخلی")

    class Meta:
        verbose_name = "درخواست همکاری"
        verbose_name_plural = "درخواست‌های همکاری"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} {self.last_name} - {self.email}"


class CustomerSatisfaction(models.Model):
    name = models.CharField(max_length=150, verbose_name="نام مشتری")
    role = models.CharField(max_length=150, verbose_name="سمت / شغل")
    body = models.TextField(verbose_name="متن نظر")
    img = models.ImageField(
        upload_to="customer_reviews/", blank=True, null=True, verbose_name="تصویر مشتری"
    )

    class Meta:
        verbose_name = "نظر مشتری"
        verbose_name_plural = "نظرات مشتریان"
        ordering = ["-id"]  # آخرین نظرها اول نمایش داده شوند

    def __str__(self):
        return f"{self.name} - {self.role}"


class Newsletter(models.Model):
    email = models.EmailField(unique=True, verbose_name="ایمیل")
    ip = models.GenericIPAddressField(blank=True, null=True, verbose_name="آی‌پی")
    browser = models.CharField(
        max_length=200, blank=True, null=True, verbose_name="مرورگر"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="تاریخ ثبت")
    is_active = models.BooleanField(default=True, verbose_name="عضویت فعال")
    unsubscribed_at = models.DateTimeField(blank=True, null=True, verbose_name="تاریخ لغو عضویت")

    class Meta:
        verbose_name = "عضو خبرنامه"
        verbose_name_plural = "اعضای خبرنامه"
        ordering = ["-created_at"]

    def __str__(self):
        return self.email
