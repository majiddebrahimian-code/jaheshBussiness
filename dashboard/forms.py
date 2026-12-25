from django import forms
from django.utils.html import strip_tags
from blog.models import Post, Category


from website.models import (
    SiteSetting,
    TeamMember,
    Service,
    CustomerSatisfaction,
    AboutUs,
    Milestone,
    Counter,
    WhyJoinUs,
    ContactUs,
    Career,
)

from django.contrib.auth.forms import SetPasswordForm, UserCreationForm, UserChangeForm
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from .permissions import DASHBOARD_MENUS

User = get_user_model()


class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ["title", "body", "category", "status", "publish", "image", "seo_title", "seo_description", "focus_keyword", "canonical_url", "robots_index", "og_image"]
        widgets = {
            "title": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "عنوان پست را وارد کنید"}
            ),
            "category": forms.Select(attrs={"class": "form-control"}),
            "status": forms.Select(attrs={"class": "form-control"}),
            "publish": forms.DateTimeInput(attrs={"class": "form-control", "type": "datetime-local"}),
            "image": forms.FileInput(attrs={"class": "form-control", "accept": "image/*"}),
            "seo_title": forms.TextInput(attrs={"class": "form-control", "maxlength": 60}),
            "seo_description": forms.Textarea(attrs={"class": "form-control", "rows": 3, "maxlength": 160}),
            "focus_keyword": forms.TextInput(attrs={"class": "form-control"}),
            "canonical_url": forms.URLInput(attrs={"class": "form-control", "dir": "ltr", "placeholder": "https://..."}),
            "robots_index": forms.CheckboxInput(attrs={"class": "custom-control-input"}),
            "og_image": forms.FileInput(attrs={"class": "form-control", "accept": "image/*"}),
        }


    def clean(self):
        cleaned_data = super().clean()
        if (
            cleaned_data.get("status") == Post.Status.SCHEDULED
            and cleaned_data.get("publish") is None
        ):
            self.add_error("publish", "A scheduled post needs a publication date and time.")

        title = (cleaned_data.get("title") or "").strip()
        body_text = " ".join(strip_tags(cleaned_data.get("body") or "").split())
        if not (cleaned_data.get("seo_title") or "").strip():
            cleaned_data["seo_title"] = title[:60]
        if not (cleaned_data.get("focus_keyword") or "").strip():
            cleaned_data["focus_keyword"] = title[:120]
        if not (cleaned_data.get("seo_description") or "").strip():
            cleaned_data["seo_description"] = body_text[:160]
        return cleaned_data


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name"]
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "نام دسته‌بندی را وارد کنید",
                }
            ),
        }


class SiteSettingForm(forms.ModelForm):
    IMAGE_FIELDS = (
        "hero_pic",
        "website_favicon",
        "website_logo",
        "website_loading_pic",
        "about_us_pic",
        "services_pic",
        "blog_pic",
        "contact_us_pic",
        "career_pic",
        "home_case_image",
    )

    initial_fetch_count = forms.IntegerField(
        label="تعداد توییت‌های اولیه",
        min_value=1,
        max_value=100,
        initial=10,
        required=False,
        widget=forms.NumberInput(
            attrs={
                "class": "form-control",
                "min": 1,
                "max": 100,
            }
        ),
    )


    x_user_id = forms.RegexField(
        regex=r"^[0-9]+$",
        label="شناسه عددی حساب X",
        max_length=100,
        required=False,
        error_messages={
            "invalid": "شناسه حساب X باید فقط شامل اعداد باشد.",
        },
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "مثال: 17919972",
                "dir": "ltr",
                "inputmode": "numeric",
            }
        ),
    )

    class Meta:
        model = SiteSetting
        fields = [
            "site_title", "site_descr", "website_logo", "website_favicon",
            "website_loading_pic", "hero_title", "hero_subject", "hero_descr",
            "hero_pic", "video_intro_title", "video_intro_body", "video_intro_link",
            "cta_title", "cta_body", "footer_phone", "footer_email", "footer_address",
            "working_hours", "footer_copyright", "instagram_link", "linkedin_link","x_username",
            "about_us_pic", "services_pic", "blog_pic", "contact_us_pic", "career_pic",
            "home_case_kicker", "home_case_title", "home_case_body",
            "home_case_item_one", "home_case_item_two", "home_case_item_three",
            "home_case_button_text", "home_case_image",
            "public_background_color", "public_header_color", "public_primary_color",
            "public_accent_color", "public_text_color",
        ]
        widgets = {
            "site_title": forms.TextInput(attrs={"class": "form-control"}),
            "site_descr": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "hero_title": forms.TextInput(attrs={"class": "form-control"}),
            "hero_subject": forms.TextInput(attrs={"class": "form-control"}),
            "hero_descr": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "video_intro_title": forms.TextInput(attrs={"class": "form-control"}),
            "video_intro_link": forms.URLInput(attrs={"class": "form-control"}),
            "cta_title": forms.TextInput(attrs={"class": "form-control"}),
            "cta_body": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "footer_phone": forms.TextInput(attrs={"class": "form-control"}),
            "footer_email": forms.EmailInput(attrs={"class": "form-control"}),
            "footer_address": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "footer_copyright": forms.TextInput(attrs={"class": "form-control"}),
            "instagram_link": forms.URLInput(attrs={"class": "form-control"}),
            "linkedin_link": forms.URLInput(attrs={"class": "form-control"}),
            "x_username": forms.TextInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "مثال: Madeh_raheb",
                    "dir": "ltr",
                    "maxlength": "15",
                    }
            ),
            "working_hours": forms.TextInput(attrs={"class": "form-control"}),
            "hero_pic": forms.FileInput(attrs={"class": "form-control-file", "accept": "image/*"}),
            "website_favicon": forms.FileInput(attrs={"class": "form-control-file", "accept": "image/*"}),
            "website_logo": forms.FileInput(attrs={"class": "form-control-file", "accept": "image/*"}),
            "website_loading_pic": forms.FileInput(attrs={"class": "form-control-file", "accept": "image/*"}),
            "about_us_pic": forms.FileInput(attrs={"class": "form-control-file", "accept": "image/*"}),
            "services_pic": forms.FileInput(attrs={"class": "form-control-file", "accept": "image/*"}),
            "blog_pic": forms.FileInput(attrs={"class": "form-control-file", "accept": "image/*"}),
            "contact_us_pic": forms.FileInput(attrs={"class": "form-control-file", "accept": "image/*"}),
            "career_pic": forms.FileInput(attrs={"class": "form-control-file", "accept": "image/*"}),
            "home_case_kicker": forms.TextInput(attrs={"class": "form-control"}), "home_case_title": forms.TextInput(attrs={"class": "form-control"}), "home_case_body": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "home_case_item_one": forms.TextInput(attrs={"class": "form-control"}), "home_case_item_two": forms.TextInput(attrs={"class": "form-control"}), "home_case_item_three": forms.TextInput(attrs={"class": "form-control"}),
            "home_case_image": forms.FileInput(attrs={"class": "form-control-file", "accept": "image/*"}), "home_case_button_text": forms.TextInput(attrs={"class": "form-control"}),
            "public_background_color": forms.TextInput(attrs={"class": "form-control form-control-color", "type": "color"}),
            "public_header_color": forms.TextInput(attrs={"class": "form-control form-control-color", "type": "color"}),
            "public_primary_color": forms.TextInput(attrs={"class": "form-control form-control-color", "type": "color"}),
            "public_accent_color": forms.TextInput(attrs={"class": "form-control form-control-color", "type": "color"}),
            "public_text_color": forms.TextInput(attrs={"class": "form-control form-control-color", "type": "color"}),
        }

    def clean(self):
        cleaned_data = super().clean()
        for field_name in self.IMAGE_FIELDS:
            uploaded_file = cleaned_data.get(field_name)
            if uploaded_file and uploaded_file.size > 5 * 1024 * 1024:
                self.add_error(field_name, "حجم هر تصویر باید حداکثر ۵ مگابایت باشد.")
        return cleaned_data


class ContactManagementForm(forms.ModelForm):
    class Meta:
        model = ContactUs
        fields = ["status", "assigned_to", "internal_note"]
        widgets = {
            "status": forms.Select(attrs={"class": "form-control"}),
            "assigned_to": forms.Select(attrs={"class": "form-control"}),
            "internal_note": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = User.objects.filter(is_staff=True, is_active=True)


class CareerManagementForm(forms.ModelForm):
    class Meta:
        model = Career
        fields = ["status", "assigned_to", "internal_note"]
        widgets = {
            "status": forms.Select(attrs={"class": "form-control"}),
            "assigned_to": forms.Select(attrs={"class": "form-control"}),
            "internal_note": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = User.objects.filter(is_staff=True, is_active=True)


class TeamMemberForm(forms.ModelForm):
    class Meta:
        model = TeamMember
        fields = ["name", "role", "profile_pic", "biography"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "role": forms.TextInput(attrs={"class": "form-control"}),
            "biography": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
        }


class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ["title", "desc", "body", "image"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "image": forms.FileInput(attrs={"class": "form-control-file"}),
        }


class CustomerSatisfactionForm(forms.ModelForm):
    class Meta:
        model = CustomerSatisfaction
        fields = ["name", "role", "body", "img"]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "role": forms.TextInput(attrs={"class": "form-control"}),
            "body": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "img": forms.FileInput(attrs={"class": "form-control-file"}),
        }


# اول گروه‌ها رو خودکار بساز
def create_default_groups():
    for menu in DASHBOARD_MENUS:
        Group.objects.get_or_create(name=menu["group"])


class UserCreateForm(UserCreationForm):
    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "is_active",
            "is_staff",
        ]
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        create_default_groups()
        self.fields["password1"].widget = forms.PasswordInput(
            attrs={"class": "form-control"}
        )
        self.fields["password2"].widget = forms.PasswordInput(
            attrs={"class": "form-control"}
        )
        # فیلد دسترسی‌ها رو دستی اضافه می‌کنیم
        for menu in DASHBOARD_MENUS:
            self.fields[f'access_{menu["group"]}'] = forms.BooleanField(
                required=False,
                label=menu["label"],
            )

    def save(self, commit=True):
        user = super().save(commit=False)
        if commit:
            user.save()
            for menu in DASHBOARD_MENUS:
                group = Group.objects.get(name=menu["group"])
                if self.cleaned_data.get(f'access_{menu["group"]}'):
                    user.groups.add(group)
                else:
                    user.groups.remove(group)
        return user


class UserPasswordResetForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].widget.attrs.update({"class": "form-control"})
        self.fields["new_password2"].widget.attrs.update({"class": "form-control"})


class UserEditForm(forms.ModelForm):
    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "is_active",
            "is_staff",
        ]
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        create_default_groups()
        user = self.instance
        for menu in DASHBOARD_MENUS:
            self.fields[f'access_{menu["group"]}'] = forms.BooleanField(
                required=False,
                label=menu["label"],
                initial=(
                    user.groups.filter(name=menu["group"]).exists()
                    if user.pk
                    else False
                ),
            )

    def save(self, commit=True):
        user = super().save(commit=False)
        if commit:
            user.save()
            for menu in DASHBOARD_MENUS:
                group = Group.objects.get(name=menu["group"])
                if self.cleaned_data.get(f'access_{menu["group"]}'):
                    user.groups.add(group)
                else:
                    user.groups.remove(group)
        return user


class AboutUsForm(forms.ModelForm):
    class Meta:
        model = AboutUs
        fields = ["title", "body"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
        }


class MilestoneForm(forms.ModelForm):
    class Meta:
        model = Milestone
        fields = ["year", "title", "body"]
        widgets = {
            "year": forms.NumberInput(attrs={"class": "form-control"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "body": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }


class CounterForm(forms.ModelForm):
    class Meta:
        model = Counter
        fields = ["coffee", "customer", "active", "project"]
        widgets = {
            "coffee": forms.NumberInput(attrs={"class": "form-control"}),
            "customer": forms.NumberInput(attrs={"class": "form-control"}),
            "active": forms.NumberInput(attrs={"class": "form-control"}),
            "project": forms.NumberInput(attrs={"class": "form-control"}),
        }


class WhyJoinUsForm(forms.ModelForm):
    class Meta:
        model = WhyJoinUs
        fields = ["title", "body", "order"]
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "body": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "order": forms.NumberInput(attrs={"class": "form-control"}),
        }
