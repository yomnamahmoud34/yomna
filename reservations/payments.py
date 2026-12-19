from decimal import Decimal

import stripe
from django.conf import settings
from django.urls import reverse

from .models import Payment


def create_checkout_session(request, payment):
    reservation = payment.reservation
    description = (
        f"Late-arrival extension for {reservation.space.name}"
        if payment.kind == Payment.Kind.LATE_EXTENSION
        else f"Parking at {reservation.space.name}"
    )
    session = stripe.checkout.Session.create(
        api_key=settings.STRIPE_SECRET_KEY,
        mode="payment",
        payment_method_types=["card"],
        customer_email=reservation.customer_email,
        client_reference_id=str(payment.pk),
        metadata={
            "payment_id": str(payment.pk),
            "reservation_id": str(reservation.pk),
        },
        line_items=[
            {
                "quantity": 1,
                "price_data": {
                    "currency": "usd",
                    "unit_amount": int(Decimal(payment.amount) * 100),
                    "product_data": {
                        "name": description,
                        "description": (
                            "30-minute late-arrival extension"
                            if payment.kind == Payment.Kind.LATE_EXTENSION
                            else "Parking reservation"
                        ),
                    },
                },
            }
        ],
        success_url=(
            request.build_absolute_uri(reverse("payment_return"))
            + "?session_id={CHECKOUT_SESSION_ID}"
        ),
        cancel_url=request.build_absolute_uri(reverse("reservation_history")),
    )
    payment.stripe_session_id = session.id
    payment.save(update_fields=["stripe_session_id"])
    return session.url


def expire_checkout_session(session_id):
    return stripe.checkout.Session.expire(
        session_id,
        api_key=settings.STRIPE_SECRET_KEY,
    )
