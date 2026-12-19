from datetime import datetime, timedelta
import logging
import math
from pathlib import Path

import stripe
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseServerError,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .forms import (
    ParkingOperatorRegistrationForm,
    ParkingReservationForm,
    RestaurantSearchForm,
    StudentRegistrationForm,
    VehicleForm,
)
from .models import (
    ParkingSchedule,
    ParkingSpace,
    Payment,
    Reservation,
    School,
    SensorEvent,
    StudentProfile,
    Vehicle,
)
from .services import (
    apply_paid_late_extension,
    calculate_reservation_price,
    create_reservation,
    extend_late_arrival,
    has_reservation_conflict,
    is_available_for_interval,
    process_simulated_detection,
    refresh_late_reservations,
    prepare_late_extension_payment,
    space_is_reservable,
    student_can_reserve_space,
    validate_reservation_eligibility,
)
from .payments import create_checkout_session, expire_checkout_session


SESSION_RESERVATIONS_KEY = "parkingbreeze_reservations"
logger = logging.getLogger(__name__)


def _parse_aware_datetime(value):
    parsed = datetime.fromisoformat(value)
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed.astimezone(timezone.get_current_timezone())


GAS_STATIONS = [
    {
        "name": "Oceanside Fuel Stop (Sample)",
        "address": "Illustrative area near Oceanside, Long Island, NY",
        "area": "Oceanside",
        "latitude": 40.639100,
        "longitude": -73.638800,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Lynbrook Fuel Stop (Sample)",
        "address": "Illustrative area near Lynbrook, Long Island, NY",
        "area": "Lynbrook",
        "latitude": 40.655200,
        "longitude": -73.669900,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Rockville Centre Fuel Stop (Sample)",
        "address": "Illustrative area near Rockville Centre, Long Island, NY",
        "area": "Rockville Centre",
        "latitude": 40.659100,
        "longitude": -73.643000,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "East Rockaway Fuel Stop (Sample)",
        "address": "Illustrative area near East Rockaway, Long Island, NY",
        "area": "East Rockaway",
        "latitude": 40.642800,
        "longitude": -73.667900,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Baldwin Fuel Stop (Sample)",
        "address": "Illustrative area near Baldwin, Long Island, NY",
        "area": "Baldwin",
        "latitude": 40.657300,
        "longitude": -73.607200,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Freeport Fuel Stop (Sample)",
        "address": "Illustrative area near Freeport, Long Island, NY",
        "area": "Freeport",
        "latitude": 40.658300,
        "longitude": -73.581900,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Valley Stream Fuel Stop (Sample)",
        "address": "Illustrative area near Valley Stream, Long Island, NY",
        "area": "Valley Stream",
        "latitude": 40.665000,
        "longitude": -73.707200,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Malverne Fuel Stop (Sample)",
        "address": "Illustrative area near Malverne, Long Island, NY",
        "area": "Malverne",
        "latitude": 40.675200,
        "longitude": -73.673500,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Brentwood Fuel Stop (Sample)",
        "address": "Illustrative area near Brentwood, Long Island, NY",
        "area": "Brentwood",
        "latitude": 40.782400,
        "longitude": -73.243900,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Smithtown Fuel Stop (Sample)",
        "address": "Illustrative area near Smithtown, Long Island, NY",
        "area": "Smithtown",
        "latitude": 40.857100,
        "longitude": -73.198800,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Huntington Fuel Stop (Sample)",
        "address": "Illustrative area near Huntington, Long Island, NY",
        "area": "Huntington",
        "latitude": 40.870000,
        "longitude": -73.423800,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Bay Shore Fuel Stop (Sample)",
        "address": "Illustrative area near Bay Shore, Long Island, NY",
        "area": "Bay Shore",
        "latitude": 40.727000,
        "longitude": -73.243800,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Riverhead Fuel Stop (Sample)",
        "address": "Illustrative area near Riverhead, Long Island, NY",
        "area": "Riverhead",
        "latitude": 40.918500,
        "longitude": -72.660100,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Patchogue Fuel Stop (Sample)",
        "address": "Illustrative area near Patchogue, Long Island, NY",
        "area": "Patchogue",
        "latitude": 40.767200,
        "longitude": -73.013200,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Stony Brook Fuel Stop (Sample)",
        "address": "Illustrative area near Stony Brook, Long Island, NY",
        "area": "Stony Brook",
        "latitude": 40.927200,
        "longitude": -73.138800,
        "fuel": "Sample gas station listing",
    },
    {
        "name": "Pike & 4th Fuel Stop",
        "address": "410 Pike Street, Seattle, WA",
        "area": "Downtown Seattle",
        "latitude": 47.609200,
        "longitude": -122.336200,
        "fuel": "Gas · convenience store",
    },
    {
        "name": "Capitol Hill Fuel",
        "address": "100 Broadway East, Seattle, WA",
        "area": "Capitol Hill",
        "latitude": 47.619100,
        "longitude": -122.320800,
        "fuel": "Gas · air",
    },
    {
        "name": "Harbor Avenue Fuel",
        "address": "1500 Western Avenue, Seattle, WA",
        "area": "Downtown Seattle",
        "latitude": 47.608400,
        "longitude": -122.341800,
        "fuel": "Gas · convenience store",
    },
]

LONG_ISLAND_NEIGHBORHOODS = [
    "Oceanside",
    "Lynbrook",
    "Rockville Centre",
    "East Rockaway",
    "Baldwin",
    "Freeport",
    "Valley Stream",
    "Malverne",
    "Brentwood",
    "Smithtown",
    "Huntington",
    "Bay Shore",
    "Riverhead",
    "Patchogue",
    "Stony Brook",
]

SEARCH_CENTERS = {
    "oceanside": (40.638700, -73.640100, 14),
    "lynbrook": (40.654800, -73.671800, 14),
    "rockville centre": (40.658700, -73.641200, 14),
    "east rockaway": (40.642000, -73.669900, 14),
    "baldwin": (40.656500, -73.608700, 14),
    "freeport": (40.657600, -73.583200, 14),
    "valley stream": (40.664300, -73.708500, 14),
    "malverne": (40.674500, -73.674800, 14),
    "brentwood": (40.781200, -73.246200, 14),
    "smithtown": (40.855900, -73.200700, 14),
    "huntington": (40.868200, -73.425700, 14),
    "bay shore": (40.725100, -73.245400, 14),
    "riverhead": (40.917000, -72.662000, 14),
    "patchogue": (40.765700, -73.015100, 14),
    "stony brook": (40.925700, -73.140900, 14),
    "long island": (40.657000, -73.645000, 11),
    "seattle": (47.606200, -122.332100, 12),
}

RESTAURANTS = [
    {
        "name": "Juniper & Rye",
        "cuisine": "Pacific Northwest",
        "area": "Downtown Seattle",
        "address": "512 Pine Street, Seattle, WA",
        "price": "$$",
        "rating": "4.9",
        "max_party_size": 6,
        "weekdays": [1, 2, 3, 4, 5, 6],
        "slots": [
            {"time": "17:30", "tables": 3},
            {"time": "18:00", "tables": 2},
            {"time": "19:00", "tables": 0},
        ],
        "color": "sage",
        "icon": "JR",
    },
    {
        "name": "Tide & Thyme",
        "cuisine": "Seafood",
        "area": "Pike Place Market",
        "address": "88 Western Avenue, Seattle, WA",
        "price": "$$$",
        "rating": "4.8",
        "max_party_size": 4,
        "weekdays": [0, 1, 2, 3, 4, 5],
        "slots": [
            {"time": "17:00", "tables": 2},
            {"time": "18:30", "tables": 1},
            {"time": "19:00", "tables": 3},
        ],
        "color": "ocean",
        "icon": "TT",
    },
    {
        "name": "Little Cedar Diner",
        "cuisine": "American",
        "area": "Capitol Hill",
        "address": "1420 East Pine Street, Seattle, WA",
        "price": "$",
        "rating": "4.7",
        "max_party_size": 8,
        "weekdays": [0, 1, 2, 3, 4, 5, 6],
        "slots": [
            {"time": "17:00", "tables": 4},
            {"time": "18:00", "tables": 1},
            {"time": "19:30", "tables": 2},
        ],
        "color": "terracotta",
        "icon": "LC",
    },
]


def home(request):
    location = request.GET.get("location", "").strip()
    latitude = request.GET.get("lat", "").strip()
    longitude = request.GET.get("lng", "").strip()
    arrival = request.GET.get("arrival", "").strip()
    departure = request.GET.get("departure", "").strip()
    category = request.GET.get("category", "parking")
    if category not in ("parking", "gas"):
        category = "parking"

    search_term = location.casefold()
    nearby_origin = None
    try:
        if latitude or longitude:
            nearby_latitude = float(latitude)
            nearby_longitude = float(longitude)
            if not (
                -90 <= nearby_latitude <= 90
                and -180 <= nearby_longitude <= 180
            ):
                raise ValueError
            nearby_origin = (nearby_latitude, nearby_longitude)
    except ValueError:
        messages.error(request, "Your location coordinates were invalid.")

    inventory_search_term = search_term or (
        "" if nearby_origin else "long island"
    )
    selected_interval = None
    try:
        selected_arrival = _parse_aware_datetime(arrival)
        selected_departure = _parse_aware_datetime(departure)
        if selected_departure > selected_arrival:
            selected_interval = (selected_arrival, selected_departure)
    except ValueError:
        pass

    spots = []
    map_spots = []
    for space in (
        ParkingSpace.objects.filter(is_active=True)
        .select_related("school")
        .prefetch_related("schedules")
    ):
        if nearby_origin is None and not any(
            inventory_search_term in value.casefold()
            for value in (space.name, space.address)
        ):
            continue
        distance_miles = None
        if nearby_origin:
            lat1, lon1 = map(math.radians, nearby_origin)
            lat2, lon2 = map(math.radians, (float(space.latitude), float(space.longitude)))
            distance = 2 * math.asin(
                math.sqrt(
                    math.sin((lat2 - lat1) / 2) ** 2
                    + math.cos(lat1)
                    * math.cos(lat2)
                    * math.sin((lon2 - lon1) / 2) ** 2
                )
            ) * 3958.7613
            if distance > 25:
                continue
            distance_miles = round(distance, 1)
        if selected_interval:
            availability_interval = selected_interval
        else:
            now = timezone.now()
            availability_interval = (now, now + timedelta(seconds=1))
        is_booked = has_reservation_conflict(space, *availability_interval)
        available = is_available_for_interval(space, *availability_interval)
        requires_student = (
            space.space_type == ParkingSpace.SpaceType.SCHOOL_LOT
            or bool(space.school_id)
        )
        school_approved = (
            bool(
                space.school_id
                and space.school.participation_status
                == School.ParticipationStatus.APPROVED
            )
            if requires_student
            else True
        )
        space_authorized = space_is_reservable(space)
        item = {
            "name": space.name,
            "address": space.address,
            "price": space.hourly_rate,
            "space_type": space.get_space_type_display(),
            "is_sample": space.is_sample,
            "latitude": float(space.latitude),
            "longitude": float(space.longitude),
            "available": available,
            "space_id": space.pk,
            "features": [space.get_space_type_display()],
            "icon": "P",
            "color": "blue",
            "requires_student": requires_student,
            "school_approved": school_approved,
            "space_authorized": space_authorized,
            "is_booked": is_booked,
            "can_reserve": student_can_reserve_space(request.user, space),
            "space_number": space.space_number,
            "school_name": space.school.name if space.school_id else "",
            "distance_miles": distance_miles,
            "authorized_schedules": [
                f"{schedule.get_weekday_display()} "
                f"{schedule.opens_at.strftime('%I:%M %p').lstrip('0')}–"
                f"{schedule.closes_at.strftime('%I:%M %p').lstrip('0')}"
                for schedule in space.schedules.filter(is_authorized=True)
            ],
        }
        spots.append(item)
        map_spots.append(
            {
                "name": space.name,
                "latitude": float(space.latitude),
                "longitude": float(space.longitude),
                "price": str(space.hourly_rate),
                "space_id": space.pk,
                "kind": "parking",
                "available": available,
                "is_booked": is_booked,
                "is_sample": space.is_sample,
                "can_reserve": student_can_reserve_space(request.user, space),
                "requires_student": requires_student,
                "school_approved": school_approved,
                "space_authorized": space_authorized,
                "school_name": space.school.name if space.school_id else "",
                "space_number": space.space_number,
            }
        )

    gas_stations = [
        {**station, "is_sample": True}
        for station in GAS_STATIONS
        if not inventory_search_term
        or any(
            inventory_search_term in value.casefold()
            for value in (station["area"], station["name"], station["address"])
        )
    ]
    if category == "gas":
        map_spots = [
            {
                "name": station["name"],
                "latitude": station["latitude"],
                "longitude": station["longitude"],
                "kind": "gas",
                "is_sample": True,
            }
            for station in gas_stations
        ]

    center_match = next(
        (
            center
            for name, center in SEARCH_CENTERS.items()
            if name in (search_term or "long island")
        ),
        SEARCH_CENTERS["long island"],
    )
    map_center = {
        "latitude": center_match[0],
        "longitude": center_match[1],
        "zoom": center_match[2],
    }
    if search_term and not any(name in search_term for name in SEARCH_CENTERS):
        matching_locations = map_spots
        if matching_locations:
            map_center = {
                "latitude": sum(item["latitude"] for item in matching_locations)
                / len(matching_locations),
                "longitude": sum(item["longitude"] for item in matching_locations)
                / len(matching_locations),
                "zoom": 13,
            }
    elif nearby_origin:
        map_center = {
            "latitude": nearby_origin[0],
            "longitude": nearby_origin[1],
            "zoom": 13,
        }

    if nearby_origin:
        spots.sort(key=lambda item: item["distance_miles"])

    return render(
        request,
        "reservations/home.html",
        {
            "spots": spots,
            "location": location,
            "nearby_search": nearby_origin is not None,
            "arrival": arrival,
            "departure": departure,
            "category": category,
            "gas_stations": gas_stations,
            "map_spots": map_spots,
            "map_center": map_center,
            "neighborhoods": LONG_ISLAND_NEIGHBORHOODS,
            "has_searched": bool(location or arrival or departure),
        },
    )


def profile(request):
    student_profile = (
        StudentProfile.objects.select_related("school").filter(user=request.user).first()
        if request.user.is_authenticated
        else None
    )
    return render(
        request,
        "reservations/profile.html",
        {
            "student_profile": student_profile,
            "vehicles": (
                Vehicle.objects.filter(owner=request.user)
                if request.user.is_authenticated
                else []
            ),
            "student_reservations": (
                Reservation.objects.filter(user=request.user)
                .select_related("space")
                .order_by("-created_at")[:5]
                if request.user.is_authenticated
                else []
            ),
        },
    )


@transaction.atomic
def student_register(request):
    if request.user.is_authenticated:
        return redirect("profile")
    form = StudentRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        StudentProfile.objects.create(
            user=user,
            school=form.cleaned_data["school"],
            school_email=form.cleaned_data["school_email"],
        )
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(
            request,
            "Account created. Your school eligibility must be verified before "
            "you can reserve school parking.",
        )
        return redirect("profile")
    return render(request, "reservations/student_registration.html", {"form": form})


@login_required
def vehicle_registration(request):
    form = VehicleForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        vehicle = form.save(commit=False)
        vehicle.owner = request.user
        vehicle.save()
        messages.success(request, "Vehicle registered to your account.")
        return redirect("profile")
    return render(request, "reservations/vehicle_registration.html", {"form": form})


@login_required
@require_POST
def vehicle_delete(request, vehicle_id):
    vehicle = get_object_or_404(Vehicle, pk=vehicle_id, owner=request.user)
    vehicle.delete()
    messages.success(request, "Vehicle removed from your account.")
    return redirect("profile")


@login_required
@require_POST
def student_logout(request):
    logout(request)
    return redirect("home")


@require_GET
def parking_availability(request):
    arrival_input = request.GET.get("arrival")
    departure_input = request.GET.get("departure")
    arrival_at = departure_at = None
    if arrival_input or departure_input:
        try:
            arrival_at = _parse_aware_datetime(arrival_input or "")
            departure_at = _parse_aware_datetime(departure_input or "")
        except ValueError:
            return JsonResponse({"error": "Use valid arrival and departure times."}, status=400)
        if departure_at <= arrival_at:
            return JsonResponse({"error": "Departure must be after arrival."}, status=400)

    refresh_late_reservations()
    spaces = []
    for space in ParkingSpace.objects.filter(is_active=True):
        if arrival_at:
            availability_interval = (arrival_at, departure_at)
        else:
            now = timezone.now()
            availability_interval = (now, now + timedelta(seconds=1))
        is_booked = has_reservation_conflict(space, *availability_interval)
        available = is_available_for_interval(space, *availability_interval)
        spaces.append(
            {
                "id": space.pk,
                "status": (
                    "booked"
                    if is_booked
                    else "available" if available else "unavailable"
                ),
                "available": available,
                "is_booked": is_booked,
                "can_reserve": student_can_reserve_space(request.user, space),
                "requires_student": (
                    space.space_type == ParkingSpace.SpaceType.SCHOOL_LOT
                    or bool(space.school_id)
                ),
                "school_approved": (
                    bool(
                        space.school_id
                        and space.school.participation_status
                        == School.ParticipationStatus.APPROVED
                    )
                    if (
                        space.space_type == ParkingSpace.SpaceType.SCHOOL_LOT
                        or space.school_id
                    )
                    else True
                ),
                "space_authorized": space_is_reservable(space),
            }
        )
    response = JsonResponse(
        {"spaces": spaces, "updated_at": timezone.now().isoformat()}
    )
    response["Cache-Control"] = "no-store"
    return response


def payment_return(request):
    session_id = request.GET.get("session_id", "")
    payment = get_object_or_404(
        Payment.objects.select_related("reservation"),
        stripe_session_id=session_id,
    )
    reservation = payment.reservation
    in_session = str(reservation.pk) in request.session.get(
        SESSION_RESERVATIONS_KEY,
        [],
    )
    owned_by_user = request.user.is_authenticated and reservation.user_id == request.user.pk
    if not in_session and not owned_by_user:
        raise Http404
    return render(request, "reservations/payment_return.html", {"payment": payment})


@require_POST
def cancel_pending_payment(request, reservation_id):
    reservation = _get_session_reservation(request, reservation_id)
    payment = reservation.payments.filter(
        status=Payment.Status.PENDING,
    ).first()
    if not payment:
        messages.error(request, "There is no pending checkout to cancel.")
        return redirect("reservation_history")

    if payment.stripe_session_id:
        try:
            expire_checkout_session(payment.stripe_session_id)
        except stripe.StripeError:
            messages.error(
                request,
                "The checkout could not be canceled. Refresh bookings to check its status.",
            )
            return redirect("reservation_history")

    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        reservation = Reservation.objects.select_for_update().get(pk=reservation.pk)
        if payment.status == Payment.Status.PENDING:
            payment.status = Payment.Status.FAILED
            payment.save(update_fields=["status"])
            if (
                payment.kind == Payment.Kind.RESERVATION
                and reservation.status == Reservation.Status.PAYMENT_PENDING
            ):
                reservation.status = Reservation.Status.CANCELLED
                reservation.save(update_fields=["status"])
            messages.success(request, "Pending checkout canceled.")
        else:
            messages.error(request, "This payment has already been processed.")
    return redirect("reservation_history")


def _refund_unfulfillable_checkout(payment, checkout_session, reason):
    payment_intent = checkout_session.get("payment_intent")
    if isinstance(payment_intent, dict):
        payment_intent = payment_intent.get("id")
    if not payment_intent:
        logger.error(
            "Cannot refund checkout for payment %s: missing PaymentIntent (%s)",
            payment.pk,
            reason,
        )
        return HttpResponseServerError("Payment needs manual review.")
    try:
        stripe.Refund.create(
            payment_intent=payment_intent,
            api_key=settings.STRIPE_SECRET_KEY,
            options={"idempotency_key": f"parking-breeze-refund-{payment.pk}"},
        )
    except stripe.StripeError:
        logger.exception("Could not refund unfulfillable checkout %s", payment.pk)
        return HttpResponseServerError("Payment refund needs retry.")

    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        payment.status = Payment.Status.FAILED
        payment.stripe_payment_intent_id = str(payment_intent)
        payment.save(update_fields=["status", "stripe_payment_intent_id"])
        reservation = Reservation.objects.select_for_update().get(
            pk=payment.reservation_id,
        )
        if reservation.status == Reservation.Status.PAYMENT_PENDING:
            reservation.status = Reservation.Status.CANCELLED
            reservation.save(update_fields=["status"])
    logger.warning("Refunded checkout %s: %s", payment.pk, reason)
    return HttpResponse("Checkout refunded because the reservation could not be completed.")


@csrf_exempt
@require_POST
def stripe_webhook(request):
    if not settings.STRIPE_WEBHOOK_SECRET:
        return JsonResponse({"error": "Stripe webhooks are not configured."}, status=503)
    try:
        event = stripe.Webhook.construct_event(
            request.body,
            request.headers.get("Stripe-Signature", ""),
            settings.STRIPE_WEBHOOK_SECRET,
        )
    except ValueError:
        return HttpResponseBadRequest("Invalid Stripe event payload.")
    except stripe.SignatureVerificationError:
        return HttpResponseBadRequest("Invalid Stripe signature.")

    event_type = event["type"]
    checkout_session = event["data"]["object"]
    payment = Payment.objects.filter(
        stripe_session_id=checkout_session["id"],
    ).first()
    if not payment:
        return JsonResponse({"error": "Unknown checkout session."}, status=404)

    if event_type in (
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
    ):
        if checkout_session.get("payment_status") != "paid":
            return HttpResponse("Payment has not completed.")
        expected_amount = int(payment.amount * 100)
        if (
            checkout_session.get("amount_total") != expected_amount
            or checkout_session.get("currency") != "usd"
        ):
            return _refund_unfulfillable_checkout(
                payment,
                checkout_session,
                "Stripe amount or currency did not match the stored quote.",
            )
        metadata = checkout_session.get("metadata") or {}
        if (
            metadata.get("payment_id") != str(payment.pk)
            or metadata.get("reservation_id") != str(payment.reservation_id)
        ):
            return _refund_unfulfillable_checkout(
                payment,
                checkout_session,
                "Stripe checkout metadata did not match the pending payment.",
            )

        payment_intent = checkout_session.get("payment_intent")
        if isinstance(payment_intent, dict):
            payment_intent = payment_intent.get("id")
        try:
            with transaction.atomic():
                payment = Payment.objects.select_for_update().get(pk=payment.pk)
                if payment.status == Payment.Status.SUCCEEDED:
                    return HttpResponse("Already processed.")
                if payment.status != Payment.Status.PENDING:
                    return _refund_unfulfillable_checkout(
                        payment,
                        checkout_session,
                        "Payment was no longer pending.",
                    )
                payment.stripe_payment_intent_id = payment_intent or ""
                payment.save(update_fields=["stripe_payment_intent_id"])
                if payment.kind == Payment.Kind.LATE_EXTENSION:
                    apply_paid_late_extension(payment.pk)
                else:
                    reservation = Reservation.objects.select_for_update().get(
                        pk=payment.reservation_id,
                    )
                    if reservation.status != Reservation.Status.PAYMENT_PENDING:
                        return _refund_unfulfillable_checkout(
                            payment,
                            checkout_session,
                            "Reservation was no longer pending.",
                        )
                    reservation.status = Reservation.Status.RESERVED
                    reservation.save(update_fields=["status"])
                    payment.status = Payment.Status.SUCCEEDED
                    payment.save(update_fields=["status"])
        except ValidationError as error:
            return _refund_unfulfillable_checkout(
                payment,
                checkout_session,
                " ".join(error.messages),
            )
        return HttpResponse("Payment recorded.")

    if event_type in (
        "checkout.session.expired",
        "checkout.session.async_payment_failed",
    ):
        with transaction.atomic():
            payment = Payment.objects.select_for_update().get(pk=payment.pk)
            if payment.status == Payment.Status.PENDING:
                payment.status = Payment.Status.FAILED
                payment.save(update_fields=["status"])
                if payment.kind == Payment.Kind.RESERVATION:
                    Reservation.objects.filter(
                        pk=payment.reservation_id,
                        status=Reservation.Status.PAYMENT_PENDING,
                    ).update(status=Reservation.Status.CANCELLED)
        return HttpResponse("Pending checkout closed.")

    return HttpResponse("Event ignored.")


@transaction.atomic
def operator_registration(request):
    form = ParkingOperatorRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        space = form.save(commit=False)
        space.is_sample = False
        space.is_active = False
        space.save()
        for weekday in form.cleaned_data["weekdays"]:
            ParkingSchedule.objects.create(
                space=space,
                weekday=int(weekday),
                opens_at=form.cleaned_data["opens_at"],
                closes_at=form.cleaned_data["closes_at"],
                is_authorized=True,
            )
        messages.success(
            request,
            "Your authorized-space listing was submitted for review. "
            "It will appear in search after an administrator approves it.",
        )
        return redirect("operator_registration")
    return render(
        request,
        "reservations/operator_registration.html",
        {"form": form},
    )


@require_GET
def service_worker(request):
    worker_path = (
        Path(__file__).parent / "static" / "reservations" / "service-worker.js"
    )
    response = FileResponse(worker_path.open("rb"), content_type="application/javascript")
    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response


def restaurant_search(request):
    form = RestaurantSearchForm(request.GET or None)
    spots = []
    selected_date = None
    selected_time = None
    party_size = None

    if form.is_bound and form.is_valid():
        selected_date = form.cleaned_data["date"]
        selected_time = form.cleaned_data["time"]
        party_size = form.cleaned_data["party_size"]
        location = form.cleaned_data["location"].casefold()

        for restaurant in RESTAURANTS:
            if selected_date.weekday() not in restaurant["weekdays"]:
                continue
            if party_size > restaurant["max_party_size"]:
                continue
            if location and not any(
                location in restaurant[field].casefold()
                for field in ("name", "cuisine", "area", "address")
            ):
                continue

            slot = next(
                (
                    slot
                    for slot in restaurant["slots"]
                    if slot["time"] == selected_time.strftime("%H:%M")
                    and slot["tables"] > 0
                ),
                None,
            )
            if slot:
                spots.append({**restaurant, "available_tables": slot["tables"]})

    return render(
        request,
        "reservations/restaurants.html",
        {
            "form": form,
            "spots": spots,
            "has_searched": form.is_bound and not form.errors,
            "selected_date": selected_date,
            "selected_time": selected_time,
            "party_size": party_size,
        },
    )


def _space_statuses():
    refresh_late_reservations()
    return [
        {"space": space, "status": space.current_status()}
        for space in ParkingSpace.objects.filter(is_active=True)
    ]


def _remember_reservation(request, reservation):
    reservation_ids = request.session.get(SESSION_RESERVATIONS_KEY, [])
    reservation_ids.append(str(reservation.pk))
    request.session[SESSION_RESERVATIONS_KEY] = list(dict.fromkeys(reservation_ids))


def _get_session_reservation(request, reservation_id):
    reservation_ids = request.session.get(SESSION_RESERVATIONS_KEY, [])
    owned_by_user = request.user.is_authenticated and Reservation.objects.filter(
        pk=reservation_id,
        user=request.user,
    ).exists()
    if str(reservation_id) not in reservation_ids and not owned_by_user:
        raise Http404
    return get_object_or_404(
        Reservation.objects.select_related("space"),
        pk=reservation_id,
    )


def reservation_new(request):
    initial = {"space": request.GET.get("space")} if request.method == "GET" else {}
    if request.user.is_authenticated:
        initial["customer_name"] = request.user.get_full_name() or request.user.username
        initial["customer_email"] = request.user.email
    form = ParkingReservationForm(request.POST or None, initial=initial, user=request.user)
    quote = None
    can_confirm = False

    if request.method == "POST":
        action = request.POST.get("action")
        if form.is_valid():
            space = form.cleaned_data["space"]
            arrival_at = form.cleaned_data["arrival_at"]
            departure_at = form.cleaned_data["departure_at"]
            try:
                validate_reservation_eligibility(
                    space=space,
                    user=request.user,
                    vehicle=form.cleaned_data.get("vehicle"),
                    arrival_at=arrival_at,
                    departure_at=departure_at,
                )
            except ValidationError as error:
                form.add_error(None, " ".join(error.messages))
            else:
                quote = calculate_reservation_price(space, arrival_at, departure_at)

            if form.errors:
                pass
            elif has_reservation_conflict(space, arrival_at, departure_at):
                form.add_error(
                    None,
                    "This parking space is already reserved for part of that time.",
                )
            elif action == "confirm":
                stripe_enabled = bool(settings.STRIPE_SECRET_KEY)
                if not stripe_enabled and not form.cleaned_data["simulate_payment"]:
                    form.add_error(
                        None,
                        "Confirm the simulated payment to finish the reservation.",
                    )
                else:
                    try:
                        reservation = create_reservation(
                            space=space,
                            customer_name=form.cleaned_data["customer_name"],
                            customer_email=form.cleaned_data["customer_email"],
                            arrival_at=arrival_at,
                            departure_at=departure_at,
                            user=request.user,
                            vehicle=form.cleaned_data.get("vehicle"),
                            simulated_payment=not stripe_enabled,
                        )
                    except ValidationError as error:
                        form.add_error(None, " ".join(error.messages))
                    else:
                        if stripe_enabled:
                            payment = reservation.payments.get(
                                kind=Payment.Kind.RESERVATION,
                            )
                            try:
                                checkout_url = create_checkout_session(request, payment)
                            except stripe.StripeError:
                                logger.exception(
                                    "Could not create Stripe Checkout for reservation %s",
                                    reservation.pk,
                                )
                                with transaction.atomic():
                                    Payment.objects.filter(
                                        pk=payment.pk,
                                        status=Payment.Status.PENDING,
                                    ).update(status=Payment.Status.FAILED)
                                    Reservation.objects.filter(
                                        pk=reservation.pk,
                                        status=Reservation.Status.PAYMENT_PENDING,
                                    ).update(status=Reservation.Status.CANCELLED)
                                form.add_error(
                                    None,
                                    "Stripe test checkout could not be started. "
                                    "No payment was taken; please try again.",
                                )
                            else:
                                _remember_reservation(request, reservation)
                                return redirect(checkout_url)
                        else:
                            _remember_reservation(request, reservation)
                            messages.success(
                                request,
                                "Reservation confirmed with a simulated payment.",
                            )
                            return redirect("reservation_history")
            elif action == "preview":
                can_confirm = True
            else:
                form.add_error(
                    None,
                    "Choose to check the price or confirm the reservation.",
                )

    selected_space = (
        form.cleaned_data.get("space")
        if hasattr(form, "cleaned_data")
        else None
    )
    authorized_schedules = (
        selected_space.schedules.filter(is_authorized=True)
        if selected_space
        else []
    )
    return render(
        request,
        "reservations/reservation_form.html",
        {
            "form": form,
            "quote": quote,
            "can_confirm": can_confirm,
            "space_statuses": _space_statuses(),
            "stripe_enabled": bool(settings.STRIPE_SECRET_KEY),
            "selected_space": selected_space,
            "authorized_schedules": authorized_schedules,
        },
    )


def reservation_history(request):
    refresh_late_reservations()
    reservation_ids = [
        int(reservation_id)
        for reservation_id in request.session.get(SESSION_RESERVATIONS_KEY, [])
        if str(reservation_id).isdigit()
    ]
    reservation_query = Q(pk__in=reservation_ids)
    if request.user.is_authenticated:
        reservation_query |= Q(user=request.user)
    reservations = (
        Reservation.objects.filter(reservation_query)
        .select_related("space")
        .prefetch_related("payments", "sensor_events")
    )
    return render(
        request,
        "reservations/reservation_history.html",
        {"reservations": reservations},
    )


@require_POST
def reservation_extend(request, reservation_id):
    reservation = _get_session_reservation(request, reservation_id)
    if settings.STRIPE_SECRET_KEY:
        payment = None
        try:
            payment = prepare_late_extension_payment(reservation.pk)
            checkout_url = create_checkout_session(request, payment)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        except stripe.StripeError:
            logger.exception(
                "Could not create Stripe Checkout for late extension %s",
                reservation.pk,
            )
            if payment:
                Payment.objects.filter(
                    pk=payment.pk,
                    status=Payment.Status.PENDING,
                ).update(status=Payment.Status.FAILED)
            messages.error(
                request,
                "Stripe test checkout could not be started. No fee was charged.",
            )
        else:
            return redirect(checkout_url)
    else:
        try:
            extend_late_arrival(reservation.pk)
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(
                request,
                "Arrival window extended by 30 minutes. The $5.00 simulated fee was added.",
            )
    return redirect("reservation_history")


@require_POST
def reservation_arrival(request, reservation_id):
    reservation = _get_session_reservation(request, reservation_id)
    try:
        process_simulated_detection(
            reservation.pk,
            SensorEvent.EventType.ARRIVAL,
        )
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, "Simulated vehicle arrival detected.")
    return redirect("reservation_history")


@require_POST
def reservation_departure(request, reservation_id):
    reservation = _get_session_reservation(request, reservation_id)
    try:
        process_simulated_detection(
            reservation.pk,
            SensorEvent.EventType.DEPARTURE,
        )
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    else:
        messages.success(request, "Simulated vehicle departure detected.")
    return redirect("reservation_history")
