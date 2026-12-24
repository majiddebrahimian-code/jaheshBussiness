from django.urls import path
from . import views

# app_name = "website"
urlpatterns = [
    path("", views.index_view, name="index"),
    path("about/", views.about_view, name="about"),
    path("services/", views.services_view, name="services"),
    path("contact/", views.contact_us_view, name="contact_us"),
    path("career/", views.career_view, name="career"),
    # path("services/<slug:slug>/", views.service_detail_view, name="service_detail"),
    path("services/<int:pk>/", views.service_detail_view, name="service_detail"),
    path(
        "newsletter/subscribe/", views.newsletter_subscribe, name="newsletter_subscribe"
    ),
]
