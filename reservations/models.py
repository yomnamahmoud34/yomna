import uuid
from decimal import Decimal

from django.db import models
from django.conf import settings
from django.utils import timezone


class School(models.Model):
    class County(models.TextChoices):
        NASSAU = "nassau", "Nassau County"
        SUFFOLK = "suffolk", "Suffolk County"

    class InstitutionType(models.TextChoices):
        PUBLIC_HIGH_SCHOOL = "public_high_school", "Public high school"
        PRIVATE_HIGH_SCHOOL = "private_high_school", "Private high school"
        COLLEGE = "college", "College"
        UNIVERSITY = "university", "University"

    class ParticipationStatus(models.TextChoices):
        PENDING = "pending", "Pending school approval"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    name = models.CharField(max_length=180, unique=True)
    county = models.CharField(max_length=10, choices=County.choices)
    institution_type = models.CharField(max_length=24, choices=InstitutionType.choices)
    participation_status = models.CharField(
        max_length=12,
        choices=ParticipationStatus.choices,
        default=ParticipationStatus.PENDING,
    )
    participation_approved_at = models.DateTimeField(null=True, blank=True)
    participation_approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="approved_schools",
    )

    class Meta:
        ordering = ["county", "name"]

    def __str__(self):
        return self.name


class StudentProfile(models.Model):
    class VerificationStatus(models.TextChoices):
        PENDING = "pending", "Pending verification"
        VERIFIED = "verified", "Verified"
        REJECTED = "rejected", "Not verified"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="student_profile",
    )
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="students")
    school_email = models.EmailField()
    verification_status = models.CharField(
        max_length=12,
        choices=VerificationStatus.choices,
        default=VerificationStatus.PENDING,
    )
    verified_until = models.DateField(null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="verified_students",
    )

    class Meta:
        ordering = ["user__last_name", "user__first_name"]

    @property
    def is_eligible(self):
        return (
            self.verification_status == self.VerificationStatus.VERIFIED
            and self.verified_until is not None
            and self.verified_until >= timezone.localdate()
        )

    def __str__(self):
        return f"{self.user} at {self.school}"


class Vehicle(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="vehicles",
    )
    make = models.CharField(max_length=60)
    model = models.CharField(max_length=60)
    year = models.PositiveSmallIntegerField()
    color = models.CharField(max_length=40, blank=True)
    license_plate = models.CharField(max_length=16, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["make", "model", "license_plate"]

    def save(self, *args, **kwargs):
        self.license_plate = self.license_plate.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.year} {self.make} {self.model} ({self.license_plate})"


class ParkingSpace(models.Model):
    class SpaceType(models.TextChoices):
        SCHOOL_LOT = "school_lot", "School outdoor lot"
        DRIVEWAY = "driveway", "Private residential driveway"
        STREET = "street", "Authorized street parking"

    name = models.CharField(max_length=120, unique=True)
    address = models.CharField(max_length=255)
    school = models.ForeignKey(
        School,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="parking_spaces",
    )
    space_number = models.CharField(max_length=20, blank=True)
    space_type = models.CharField(
        max_length=20,
        choices=SpaceType.choices,
        default=SpaceType.SCHOOL_LOT,
    )
    hourly_rate = models.DecimalField(max_digits=7, decimal_places=2)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, default=47.606200)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, default=-122.332100)
    operator_name = models.CharField(max_length=120, blank=True)
    operator_email = models.EmailField(blank=True)
    authorization_confirmed = models.BooleanField(default=False)
    is_sample = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    reservation_lock_version = models.PositiveBigIntegerField(default=0, editable=False)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["school", "space_number"],
                condition=(
                    models.Q(school__isnull=False)
                    & ~models.Q(space_number="")
                    & models.Q(is_sample=False)
                ),
                name="unique_numbered_space_per_school",
            ),
        ]

    def __str__(self):
        return self.name

    def current_status(self, at=None):
        at = at or timezone.now()
        occupied = self.reservations.filter(
            status=Reservation.Status.OCCUPIED,
        ).order_by("arrival_at").first()
        if occupied:
            return Reservation.Status.OCCUPIED

        late = self.reservations.filter(
            status=Reservation.Status.LATE,
            departure_at__gt=at,
        ).order_by("arrival_at").first()
        if late:
            return Reservation.Status.LATE

        reserved = self.reservations.filter(
            status__in=[
                Reservation.Status.PAYMENT_PENDING,
                Reservation.Status.RESERVED,
            ],
            departure_at__gt=at,
        ).order_by("arrival_at").first()
        return reserved.status if reserved else Reservation.Status.AVAILABLE


class Reservation(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = "available", "Available"
        PAYMENT_PENDING = "payment_pending", "Payment pending"
        RESERVED = "reserved", "Reserved"
        OCCUPIED = "occupied", "Occupied"
        LATE = "late", "Late"
        CANCELLED = "cancelled", "Cancelled"

    space = models.ForeignKey(
        ParkingSpace,
        on_delete=models.PROTECT,
        related_name="reservations",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="parking_reservations",
    )
    vehicle = models.ForeignKey(
        Vehicle,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reservations",
    )
    public_reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    customer_name = models.CharField(max_length=120)
    customer_email = models.EmailField()
    arrival_at = models.DateTimeField()
    departure_at = models.DateTimeField()
    arrival_deadline = models.DateTimeField()
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.RESERVED,
    )
    price = models.DecimalField(max_digits=9, decimal_places=2)
    late_extension_count = models.PositiveSmallIntegerField(default=0)
    arrived_at = models.DateTimeField(null=True, blank=True)
    departed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["space", "arrival_at", "departure_at"]),
            models.Index(fields=["status", "arrival_deadline"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(departure_at__gt=models.F("arrival_at")),
                name="reservation_departure_after_arrival",
            ),
            models.CheckConstraint(
                condition=models.Q(price__gte=Decimal("0.00")),
                name="reservation_price_nonnegative",
            ),
        ]

    @classmethod
    def active_statuses(cls):
        return [
            cls.Status.PAYMENT_PENDING,
            cls.Status.RESERVED,
            cls.Status.OCCUPIED,
            cls.Status.LATE,
        ]

    def __str__(self):
        return f"{self.space} reservation {self.public_reference}"

    @property
    def total_paid(self):
        return sum(
            (
                payment.amount
                for payment in self.payments.filter(status=Payment.Status.SUCCEEDED)
            ),
            Decimal("0.00"),
        )


class Payment(models.Model):
    class Kind(models.TextChoices):
        RESERVATION = "reservation", "Reservation"
        LATE_EXTENSION = "late_extension", "Late extension"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"

    reservation = models.ForeignKey(
        Reservation,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    amount = models.DecimalField(max_digits=9, decimal_places=2)
    simulated = models.BooleanField(default=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.SUCCEEDED,
    )
    stripe_session_id = models.CharField(max_length=255, null=True, blank=True, unique=True)
    stripe_payment_intent_id = models.CharField(max_length=255, blank=True)
    extension_arrival_at = models.DateTimeField(null=True, blank=True)
    extension_departure_at = models.DateTimeField(null=True, blank=True)
    extension_arrival_deadline = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.get_kind_display()} payment for {self.reservation}"


class ParkingSchedule(models.Model):
    class Weekday(models.IntegerChoices):
        MONDAY = 0, "Monday"
        TUESDAY = 1, "Tuesday"
        WEDNESDAY = 2, "Wednesday"
        THURSDAY = 3, "Thursday"
        FRIDAY = 4, "Friday"
        SATURDAY = 5, "Saturday"
        SUNDAY = 6, "Sunday"

    space = models.ForeignKey(
        ParkingSpace,
        on_delete=models.CASCADE,
        related_name="schedules",
    )
    weekday = models.PositiveSmallIntegerField(choices=Weekday.choices)
    opens_at = models.TimeField()
    closes_at = models.TimeField()
    is_authorized = models.BooleanField(default=False)

    class Meta:
        ordering = ["weekday"]
        constraints = [
            models.UniqueConstraint(
                fields=["space", "weekday"],
                name="unique_parking_schedule_per_day",
            ),
            models.CheckConstraint(
                condition=models.Q(closes_at__gt=models.F("opens_at")),
                name="parking_schedule_closes_after_open",
            ),
        ]

    def __str__(self):
        return f"{self.space} · {self.get_weekday_display()}"


class SensorEvent(models.Model):
    class EventType(models.TextChoices):
        ARRIVAL = "arrival", "Arrival detected"
        DEPARTURE = "departure", "Departure detected"

    class Source(models.TextChoices):
        SIMULATOR = "simulator", "Simulator"

    event_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    reservation = models.ForeignKey(
        Reservation,
        on_delete=models.PROTECT,
        related_name="sensor_events",
    )
    space = models.ForeignKey(
        ParkingSpace,
        on_delete=models.PROTECT,
        related_name="sensor_events",
    )
    event_type = models.CharField(max_length=12, choices=EventType.choices)
    source = models.CharField(
        max_length=20,
        choices=Source.choices,
        default=Source.SIMULATOR,
    )
    detected_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-detected_at"]

    def __str__(self):
        return f"{self.get_event_type_display()} at {self.space}"
