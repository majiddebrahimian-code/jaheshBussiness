from functools import wraps

from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def can_manage_blog(user):
    return user.is_authenticated and (
        user.is_superuser or user.groups.filter(name="blog_access").exists()
    )


def dashboard_staff_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not request.user.is_active or not request.user.is_staff:
            raise PermissionDenied("Dashboard access is restricted to staff users.")
        return view_func(request, *args, **kwargs)

    return wrapped


def blog_manager_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not request.user.is_active or not can_manage_blog(request.user):
            raise PermissionDenied("Blog management permission is required.")
        return view_func(request, *args, **kwargs)

    return wrapped


def can_manage_website(user):
    return user.is_authenticated and (
        user.is_superuser or user.groups.filter(name="website_access").exists()
    )


def website_manager_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not request.user.is_active or not can_manage_website(request.user):
            raise PermissionDenied("Website management permission is required.")
        return view_func(request, *args, **kwargs)

    return wrapped


def can_manage_messages(user):
    return user.is_authenticated and (
        user.is_superuser or user.groups.filter(name="messages_access").exists()
    )


def messages_manager_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not request.user.is_active or not can_manage_messages(request.user):
            raise PermissionDenied("Message management permission is required.")
        return view_func(request, *args, **kwargs)

    return wrapped


def can_manage_users(user):
    return user.is_authenticated and (
        user.is_superuser or user.groups.filter(name="users_access").exists()
    )


def users_manager_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not request.user.is_active or not can_manage_users(request.user):
            raise PermissionDenied("User management permission is required.")
        return view_func(request, *args, **kwargs)

    return wrapped


# لیست منوهای قابل دسترس
DASHBOARD_MENUS = [
    {
        "group": "blog_access",
        "label": "بلاگ",
        "icon": "fa-pencil",
    },
    {
        "group": "website_access",
        "label": "مدیریت سایت",
        "icon": "fa-cog",
    },
    {
        "group": "messages_access",
        "label": "پیام‌ها",
        "icon": "fa-comments",
    },
    {
        "group": "users_access",
        "label": "کاربران",
        "icon": "fa-users",
    },
]
