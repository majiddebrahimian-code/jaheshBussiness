from django import forms
from website.models import ContactUs, Career, Newsletter


class ContactUsForm(forms.ModelForm):
    class Meta:
        model = ContactUs
        fields = ["name", "phone", "subject", "body"]
        widgets = {
            "name": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "نام و نام خانوادگی"}
            ),
            "phone": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "شماره موبایل"}
            ),
            "subject": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "موضوع"}
            ),
            "body": forms.Textarea(
                attrs={"class": "form-control", "placeholder": "متن پیام", "rows": 5}
            ),
        }


class CareerForm(forms.ModelForm):
    class Meta:
        model = Career
        fields = [
            "name",
            "last_name",
            "email",
            "phone",
            "linkedin_profile",
            "resume",
            "cover_letter",
        ]
        widgets = {
            "name": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "نام"}
            ),
            "last_name": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "نام خانوادگی"}
            ),
            "email": forms.EmailInput(
                attrs={"class": "form-control", "placeholder": "example@domain.com"}
            ),
            "phone": forms.TextInput(
                attrs={"class": "form-control", "placeholder": "۰۹۱۲۳۴۵۶۷۸۹"}
            ),
            "linkedin_profile": forms.URLInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "https://linkedin.com/in/username",
                }
            ),
            "resume": forms.FileInput(
                attrs={"class": "form-control", "accept": ".pdf,.doc,.docx"}
            ),
            "cover_letter": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 5,
                    "placeholder": "متن نامه همراه...",
                }
            ),
        }
        labels = {
            "name": "نام",
            "last_name": "نام خانوادگی",
            "email": "ایمیل",
            "phone": "شماره تماس",
            "linkedin_profile": "پروفایل لینکدین (اختیاری)",
            "resume": "رزومه (PDF, DOC, DOCX)",
            "cover_letter": "نامه همراه (اختیاری)",
        }


class NewsletterForm(forms.ModelForm):
    class Meta:
        model = Newsletter
        fields = ["email"]
        widgets = {
            "email": forms.EmailInput(
                attrs={
                    "class": "form-control",
                    "placeholder": "آدرس ایمیل شما",
                    "required": True,
                }
            )
        }
