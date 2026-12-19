from datetime import datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
import uuid

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from .models import (
    ParkingSpace,
    ParkingSchedule,
    Payment,
    Reservation,
    School,
    SensorEvent,
    StudentProfile,
    Vehicle,
)


ARRIVAL_GRACE_PERIOD = timedelta(minutes=15)
LATE_EXTENSION_DURATION = timedelta(minutes=30)
LATE_EXTENSION_FEE = Decimal("5.00")


def _lock_parking_space(space_id):
    updated = ParkingSpace.objects.filter(pk=space_id).update(
        reservation_lock_version=F("reservation_lock_version") + 1,
    )
    if not updated:
        raise ParkingSpace.DoesNotExist
    return ParkingSpace.objects.select_for_update().get(pk=space_id)


def calculate_reservation_price(space, arrival_at, departure_at):
    duration_seconds = Decimal(str((departure_at - arrival_at).total_seconds()))
    hourly_rate = Decimal(space.hourly_rate)
    return (hourly_rate * duration_seconds / Decimal(3600)).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP,
    )


def has_reservation_conflict(space, arrival_at, departure_at, exclude=None):
    reservations = Reservation.objects.filter(
        space=space,
        status__in=Reservation.active_statuses(),
    ).filter(
        Q(arrival_at__lt=departure_at, departure_at__gt=arrival_at)
        | Q(
            payments__kind=Payment.Kind.LATE_EXTENSION,
            payments__status=Payment.Status.PENDING,
            payments__extension_arrival_at__lt=departure_at,
            payments__extension_departure_at__gt=arrival_at,
        )
    ).distinct()
    if exclude is not None:
        reservations = reservations.exclude(pk=exclude.pk)
    return reservations.exists()


def _schedule_covers_interval(space, arrival_at, departure_at):
    schedules = {
        schedule.weekday: schedule
        for schedule in space.schedules.filter(is_authorized=True)
    }
    if not schedules:
        return space.is_sample and space.space_type != ParkingSpace.SpaceType.SCHOOL_LOT

    cursor = timezone.localtime(arrival_at)
    local_departure = timezone.localtime(departure_at)
    while cursor < local_departure:
        next_day = timezone.make_aware(
            datetime.combine(cursor.date() + timedelta(days=1), time.min),
            timezone.get_current_timezone(),
        )
        segment_end = min(local_departure, next_day)
        schedule = schedules.get(cursor.weekday())
        if not schedule:
            return False
        opening = timezone.make_aware(
            datetime.combine(cursor.date(), schedule.opens_at),
            timezone.get_current_timezone(),
        )
        closing = timezone.make_aware(
            datetime.combine(cursor.date(), schedule.closes_at),
            timezone.get_current_timezone(),
        )
        if cursor < opening or segment_end > closing:
            return False
        cursor = segment_end
    return True


def space_is_reservable(space):
    if not space.is_active:
        return False
    if space.space_type == ParkingSpace.SpaceType.SCHOOL_LOT or space.school_id:
        return bool(
            space.school_id
            and space.school.participation_status
            == School.ParticipationStatus.APPROVED
            and space.space_number
            and space.schedules.filter(is_authorized=True).exists()
        )
    return True


def student_can_reserve_space(user, space):
    if space.space_type != ParkingSpace.SpaceType.SCHOOL_LOT and not space.school_id:
        return True
    if not space_is_reservable(space) or not user or not user.is_authenticated:
        return False
    profile = StudentProfile.objects.filter(user=user).first()
    return bool(
        profile
        and profile.is_eligible
        and profile.school_id == space.school_id
        and Vehicle.objects.filter(owner=user).exists()
    )


def validate_reservation_eligibility(*, space, user, vehicle, arrival_at, departure_at):
    if not space_is_reservable(space):
        raise ValidationError(
            "This space is not currently authorized for reservations."
        )

    if space.space_type == ParkingSpace.SpaceType.SCHOOL_LOT or space.school_id:
        if not user or not user.is_authenticated:
            raise ValidationError(
                "Sign in with a verified student account to reserve school parking."
            )
        profile = StudentProfile.objects.filter(user=user).first()
        if not profile or not profile.is_eligible:
            raise ValidationError(
                "School parking is limited to students with current verified eligibility."
            )
        if profile.school_id != space.school_id:
            raise ValidationError(
                "Your verified school does not match this parking space."
            )
        if not vehicle or vehicle.owner_id != user.pk:
            raise ValidationError(
                "Register and select one of your vehicles for school parking."
            )
    elif vehicle and (not user or vehicle.owner_id != user.pk):
        raise ValidationError("Select a vehicle registered to your account.")

    if not _schedule_covers_interval(space, arrival_at, departure_at):
        raise ValidationError(
            "The reservation must fit within this space's authorized parking schedule."
        )


def is_available_for_interval(space, arrival_at, departure_at):
    if not space_is_reservable(space):
        return False
    if not _schedule_covers_interval(space, arrival_at, departure_at):
        return False
    return not has_reservation_conflict(space, arrival_at, departure_at)


@transaction.atomic
def create_reservation(
    *,
    space,
    customer_name,
    customer_email,
    arrival_at,
    departure_at,
    user=None,
    vehicle=None,
    simulated_payment=True,
):
    if arrival_at <= timezone.now() or departure_at <= arrival_at:
        raise ValidationError("Choose a future arrival and a later departure.")

    locked_space = _lock_parking_space(space.pk)
    validate_reservation_eligibility(
        space=locked_space,
        user=user,
        vehicle=vehicle,
        arrival_at=arrival_at,
        departure_at=departure_at,
    )
    if has_reservation_conflict(locked_space, arrival_at, departure_at):
        raise ValidationError(
            "That space was just reserved for part of this time. Choose another time."
        )

    price = calculate_reservation_price(locked_space, arrival_at, departure_at)
    reservation = Reservation.objects.create(
        space=locked_space,
        user=user if user and user.is_authenticated else None,
        vehicle=vehicle,
        customer_name=customer_name,
        customer_email=customer_email,
        arrival_at=arrival_at,
        departure_at=departure_at,
        arrival_deadline=arrival_at + ARRIVAL_GRACE_PERIOD,
        status=(
            Reservation.Status.RESERVED
            if simulated_payment
            else Reservation.Status.PAYMENT_PENDING
        ),
        price=price,
    )
    Payment.objects.create(
        reservation=reservation,
        kind=Payment.Kind.RESERVATION,
        amount=price,
        simulated=simulated_payment,
        status=(
            Payment.Status.SUCCEEDED
            if simulated_payment
            else Payment.Status.PENDING
        ),
    )
    return reservation


def refresh_late_reservations(at=None):
    at = at or timezone.now()
    return Reservation.objects.filter(
        status=Reservation.Status.RESERVED,
        arrival_deadline__lt=at,
        arrived_at__isnull=True,
    ).update(status=Reservation.Status.LATE)


def _late_extension_window(reservation, now):
    if (
        reservation.status == Reservation.Status.RESERVED
        and reservation.arrival_deadline < now
    ):
        reservation.status = Reservation.Status.LATE
        reservation.save(update_fields=["status"])
    if reservation.status not in (
        Reservation.Status.RESERVED,
        Reservation.Status.LATE,
    ):
        raise ValidationError("Only a reserved or late booking can be extended.")

    new_deadline = max(reservation.arrival_deadline, now) + LATE_EXTENSION_DURATION
    new_arrival = new_deadline - ARRIVAL_GRACE_PERIOD
    schedule_shift = new_arrival - reservation.arrival_at
    new_departure = reservation.departure_at + schedule_shift
    if has_reservation_conflict(
        reservation.space,
        new_arrival,
        new_departure,
        exclude=reservation,
    ):
        raise ValidationError(
            "This extension would overlap another reservation. No fee was charged."
        )
    if not _schedule_covers_interval(
        reservation.space,
        new_arrival,
        new_departure,
    ):
        raise ValidationError(
            "This extension exceeds the authorized parking schedule. No fee was charged."
        )
    return new_arrival, new_departure, new_deadline


def _apply_late_extension(reservation, new_arrival, new_departure, new_deadline):
    reservation.arrival_at = new_arrival
    reservation.departure_at = new_departure
    reservation.arrival_deadline = new_deadline
    reservation.status = Reservation.Status.RESERVED
    reservation.late_extension_count += 1
    reservation.save(
        update_fields=[
            "arrival_at",
            "departure_at",
            "arrival_deadline",
            "status",
            "late_extension_count",
        ]
    )
    return reservation


def extend_late_arrival(reservation_id):
    space_id = Reservation.objects.values_list("space_id", flat=True).get(
        pk=reservation_id,
    )
    with transaction.atomic():
        _lock_parking_space(space_id)
        reservation = (
            Reservation.objects.select_for_update()
            .select_related("space")
            .get(pk=reservation_id)
        )
        if reservation.payments.filter(
            kind=Payment.Kind.LATE_EXTENSION,
            status=Payment.Status.PENDING,
        ).exists():
            raise ValidationError("A late-arrival payment is already pending.")
        new_arrival, new_departure, new_deadline = _late_extension_window(
            reservation,
            timezone.now(),
        )
        _apply_late_extension(
            reservation,
            new_arrival,
            new_departure,
            new_deadline,
        )
        Payment.objects.create(
            reservation=reservation,
            kind=Payment.Kind.LATE_EXTENSION,
            amount=LATE_EXTENSION_FEE,
        )
        return reservation


def prepare_late_extension_payment(reservation_id):
    space_id = Reservation.objects.values_list("space_id", flat=True).get(
        pk=reservation_id,
    )
    with transaction.atomic():
        _lock_parking_space(space_id)
        reservation = (
            Reservation.objects.select_for_update()
            .select_related("space")
            .get(pk=reservation_id)
        )
        if reservation.payments.filter(
            kind=Payment.Kind.LATE_EXTENSION,
            status=Payment.Status.PENDING,
        ).exists():
            raise ValidationError("A late-arrival payment is already pending.")
        new_arrival, new_departure, new_deadline = _late_extension_window(
            reservation,
            timezone.now(),
        )
        return Payment.objects.create(
            reservation=reservation,
            kind=Payment.Kind.LATE_EXTENSION,
            amount=LATE_EXTENSION_FEE,
            simulated=False,
            status=Payment.Status.PENDING,
            extension_arrival_at=new_arrival,
            extension_departure_at=new_departure,
            extension_arrival_deadline=new_deadline,
        )


def apply_paid_late_extension(payment_id):
    payment = Payment.objects.select_related("reservation__space").get(pk=payment_id)
    with transaction.atomic():
        _lock_parking_space(payment.reservation.space_id)
        payment = Payment.objects.select_for_update().select_related(
            "reservation__space"
        ).get(pk=payment_id)
        if payment.status == Payment.Status.SUCCEEDED:
            return payment.reservation
        if (
            payment.kind != Payment.Kind.LATE_EXTENSION
            or payment.status != Payment.Status.PENDING
            or not payment.extension_arrival_at
            or not payment.extension_departure_at
            or not payment.extension_arrival_deadline
        ):
            raise ValidationError("This late-arrival payment cannot be applied.")

        reservation = Reservation.objects.select_for_update().get(
            pk=payment.reservation_id,
        )
        validate_reservation_eligibility(
            space=reservation.space,
            user=reservation.user,
            vehicle=reservation.vehicle,
            arrival_at=payment.extension_arrival_at,
            departure_at=payment.extension_departure_at,
        )
        if has_reservation_conflict(
            reservation.space,
            payment.extension_arrival_at,
            payment.extension_departure_at,
            exclude=reservation,
        ):
            raise ValidationError(
                "The extension now overlaps another reservation. Contact support for a refund."
            )
        _apply_late_extension(
            reservation,
            payment.extension_arrival_at,
            payment.extension_departure_at,
            payment.extension_arrival_deadline,
        )
        payment.status = Payment.Status.SUCCEEDED
        payment.save(update_fields=["status"])
        return reservation


def process_simulated_detection(reservation_id, event_type, *, event_id=None, detected_at=None):
    detected_at = detected_at or timezone.now()
    event_id = event_id or uuid.uuid4()

    existing_event = SensorEvent.objects.filter(event_id=event_id).first()
    if existing_event:
        if (
            existing_event.reservation_id != reservation_id
            or existing_event.event_type != event_type
        ):
            raise ValidationError("This sensor event ID was already used.")
        return existing_event

    space_id = Reservation.objects.values_list("space_id", flat=True).get(
        pk=reservation_id,
    )
    with transaction.atomic():
        _lock_parking_space(space_id)
        existing_event = SensorEvent.objects.filter(event_id=event_id).first()
        if existing_event:
            if (
                existing_event.reservation_id != reservation_id
                or existing_event.event_type != event_type
            ):
                raise ValidationError("This sensor event ID was already used.")
            return existing_event

        reservation = (
            Reservation.objects.select_for_update()
            .select_related("space")
            .get(pk=reservation_id)
        )

        if event_type == SensorEvent.EventType.ARRIVAL:
            if reservation.status not in (
                Reservation.Status.RESERVED,
                Reservation.Status.LATE,
            ):
                raise ValidationError("This reservation cannot receive an arrival event.")
            if detected_at < reservation.arrival_at or detected_at >= reservation.departure_at:
                raise ValidationError("Arrival detection is outside the reserved time.")
            reservation.status = Reservation.Status.OCCUPIED
            reservation.arrived_at = detected_at
            reservation.save(update_fields=["status", "arrived_at"])
        elif event_type == SensorEvent.EventType.DEPARTURE:
            if reservation.status != Reservation.Status.OCCUPIED:
                raise ValidationError("Detect arrival before detecting departure.")
            if detected_at < reservation.arrived_at:
                raise ValidationError("Departure detection cannot be before arrival.")
            reservation.status = Reservation.Status.AVAILABLE
            reservation.departed_at = detected_at
            reservation.save(update_fields=["status", "departed_at"])
        else:
            raise ValidationError("Unsupported vehicle detection event.")

        return SensorEvent.objects.create(
            event_id=event_id,
            reservation=reservation,
            space=reservation.space,
            event_type=event_type,
            source=SensorEvent.Source.SIMULATOR,
            detected_at=detected_at,
        )
