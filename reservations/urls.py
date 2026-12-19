from django.contrib.auth import views as auth_views
from django.urls import path

from . import views


urlpatterns = [
    path("", views.home, name="home"),
    path("profile/", views.profile, name="profile"),
    path("students/register/", views.student_register, name="student_register"),
    path(
        "students/login/",
        auth_views.LoginView.as_view(
            template_name="reservations/student_login.html",
            redirect_authenticated_user=True,
        ),
        name="student_login",
    ),
    path("students/logout/", views.student_logout, name="student_logout"),
    path("vehicles/register/", views.vehicle_registration, name="vehicle_registration"),
    path(
        "vehicles/<int:vehicle_id>/delete/",
        views.vehicle_delete,
        name="vehicle_delete",
    ),
    path("operators/register/", views.operator_registration, name="operator_registration"),
    path("service-worker.js", views.service_worker, name="service_worker"),
    path(
        "api/parking/availability/",
        views.parking_availability,
        name="parking_availability",
    ),
    path("payments/stripe/webhook/", views.stripe_webhook, name="stripe_webhook"),
    path("payments/return/", views.payment_return, name="payment_return"),
    path(
        "payments/<int:reservation_id>/cancel/",
        views.cancel_pending_payment,
        name="cancel_pending_payment",
    ),
    path("restaurants/", views.restaurant_search, name="restaurant_search"),
    path("parking/reserve/", views.reservation_new, name="reservation_new"),
    path("reservations/history/", views.reservation_history, name="reservation_history"),
    path(
        "reservations/<int:reservation_id>/extend/",
        views.reservation_extend,
        name="reservation_extend",
    ),
    path(
        "reservations/<int:reservation_id>/arrival/",
        views.reservation_arrival,
        name="reservation_arrival",
    ),
    path(
        "reservations/<int:reservation_id>/departure/",
        views.reservation_departure,
        name="reservation_departure",
    ),
]
