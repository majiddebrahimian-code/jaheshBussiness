from django.urls import path
from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path("blog/posts/", views.post_list, name="post_list"),
    path("blog/posts/create/", views.post_create, name="post_create"),
    path("blog/posts/<int:pk>/edit/", views.post_edit, name="post_edit"),
    path("blog/posts/<int:pk>/delete/", views.post_delete, name="post_delete"),
    path("blog/posts/trash/", views.post_trash, name="post_trash"),
    path("blog/posts/<int:pk>/restore/", views.post_restore, name="post_restore"),
    path(
        "blog/posts/<int:pk>/permanent-delete/",
        views.post_permanent_delete,
        name="post_permanent_delete",
    ),
    path("blog/categories/", views.category_list, name="category_list"),
    path("blog/categories/create/", views.category_create, name="category_create"),
    path("blog/categories/<int:pk>/edit/", views.category_edit, name="category_edit"),
    path(
        "blog/categories/<int:pk>/delete/",
        views.category_delete,
        name="category_delete",
    ),
    path("website/setting/", views.site_setting, name="site_setting"),
    path("website/team/", views.team_list, name="team_list"),
    path("website/team/create/", views.team_create, name="team_create"),
    path("website/team/<int:pk>/edit/", views.team_edit, name="team_edit"),
    path("website/team/<int:pk>/delete/", views.team_delete, name="team_delete"),
    path("website/services/", views.service_list, name="service_list"),
    path("website/services/create/", views.service_create, name="service_create"),
    path("website/services/<int:pk>/edit/", views.service_edit, name="service_edit"),
    path(
        "website/services/<int:pk>/delete/", views.service_delete, name="service_delete"
    ),
    path("website/customers/", views.customer_list, name="customer_list"),
    path("website/customers/create/", views.customer_create, name="customer_create"),
    path("website/customers/<int:pk>/edit/", views.customer_edit, name="customer_edit"),
    path(
        "website/customers/<int:pk>/delete/",
        views.customer_delete,
        name="customer_delete",
    ),
    path("website/contacts/", views.contact_list, name="contact_list"),
    path("website/contacts/<int:pk>/", views.contact_detail, name="contact_detail"),
    path(
        "website/contacts/<int:pk>/delete/", views.contact_delete, name="contact_delete"
    ),
    path("website/newsletter/", views.newsletter_list, name="newsletter_list"),
    path("website/newsletter/export/", views.newsletter_export, name="newsletter_export"),
    path("website/newsletter/<int:pk>/toggle/", views.newsletter_toggle, name="newsletter_toggle"),
    path(
        "website/newsletter/<int:pk>/delete/",
        views.newsletter_delete,
        name="newsletter_delete",
    ),
    path("website/careers/", views.career_list, name="career_list"),
    path("website/careers/<int:pk>/", views.career_detail, name="career_detail"),
    path("website/careers/<int:pk>/delete/", views.career_delete, name="career_delete"),
    path("users/", views.user_list, name="user_list"),
    path("users/create/", views.user_create, name="user_create"),
    path("users/<int:pk>/edit/", views.user_edit, name="user_edit"),
    path("users/<int:pk>/password/", views.user_password_reset, name="user_password_reset"),
    path("users/<int:pk>/delete/", views.user_delete, name="user_delete"),
    path("users/groups/", views.group_list, name="group_list"),
    path("users/groups/create/", views.group_create, name="group_create"),
    path("users/groups/<int:pk>/delete/", views.group_delete, name="group_delete"),
    path("login/", views.dashboard_login, name="login"),
    path("logout/", views.dashboard_logout, name="logout"),
    path("website/counter/", views.counter_view, name="counter"),
    path("website/aboutus/", views.aboutus_list, name="aboutus_list"),
    path("website/aboutus/create/", views.aboutus_create, name="aboutus_create"),
    path("website/aboutus/<int:pk>/edit/", views.aboutus_edit, name="aboutus_edit"),
    path(
        "website/aboutus/<int:pk>/delete/", views.aboutus_delete, name="aboutus_delete"
    ),
    path("website/milestones/", views.milestone_list, name="milestone_list"),
    path("website/milestones/create/", views.milestone_create, name="milestone_create"),
    path(
        "website/milestones/<int:pk>/edit/", views.milestone_edit, name="milestone_edit"
    ),
    path(
        "website/milestones/<int:pk>/delete/",
        views.milestone_delete,
        name="milestone_delete",
    ),
    path("website/whyjoinus/", views.whyjoinus_list, name="whyjoinus_list"),
    path("website/whyjoinus/create/", views.whyjoinus_create, name="whyjoinus_create"),
    path(
        "website/whyjoinus/<int:pk>/edit/", views.whyjoinus_edit, name="whyjoinus_edit"
    ),
    path(
        "website/whyjoinus/<int:pk>/delete/",
        views.whyjoinus_delete,
        name="whyjoinus_delete",
    ),
    path("blog/comments/", views.comment_list, name="comment_list"),
    path(
        "blog/comments/<int:pk>/approve/", views.comment_approve, name="comment_approve"
    ),
    path("blog/comments/<int:pk>/reject/", views.comment_reject, name="comment_reject"),
    path("blog/comments/<int:pk>/delete/", views.comment_delete, name="comment_delete"),
]
