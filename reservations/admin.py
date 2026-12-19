from django.contrib import admin

from django.utils import timezone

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


@admin.register(ParkingSpace)
class ParkingSpaceAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "space_type",
        "hourly_rate",
        "operator_name",
        "is_sample",
        "is_active",
        "school",
        "space_number",
    )
    list_filter = ("space_type", "is_sample", "is_active")
    search_fields = ("name", "address", "operator_name", "operator_email")
    autocomplete_fields = ("school",)


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
    list_display = ("name", "county", "institution_type", "participation_status")
    list_filter = ("county", "institution_type", "participation_status")
    list_editable = ("participation_status",)
    search_fields = ("name",)
    readonly_fields = ("participation_approved_at", "participation_approved_by")

    def save_model(self, request, obj, form, change):
        if obj.participation_status == School.ParticipationStatus.APPROVED:
            if obj.participation_approved_at is None:
                obj.participation_approved_at = timezone.now()
            obj.participation_approved_by = request.user
        else:
            obj.participation_approved_at = None
            obj.participation_approved_by = None
        super().save_model(request, obj, form, change)


@admin.register(StudentProfile)
class StudentProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "school",
        "school_email",
        "verification_status",
        "verified_until",
    )
    list_filter = ("verification_status", "school__county", "school")
    list_editable = ("verification_status", "verified_until")
    search_fields = ("user__username", "user__email", "school_email")
    readonly_fields = ("verified_at", "verified_by")

    def save_model(self, request, obj, form, change):
        if obj.verification_status == StudentProfile.VerificationStatus.VERIFIED:
            obj.verified_at = timezone.now()
            obj.verified_by = request.user
        else:
            obj.verified_at = None
            obj.verified_by = None
            obj.verified_until = None
        super().save_model(request, obj, form, change)


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ("owner", "make", "model", "year", "license_plate")
    search_fields = ("owner__username", "license_plate", "make", "model")
    readonly_fields = ("created_at",)


@admin.register(ParkingSchedule)
class ParkingScheduleAdmin(admin.ModelAdmin):
    list_display = ("space", "weekday", "opens_at", "closes_at", "is_authorized")
    list_filter = ("weekday", "is_authorized")
    list_editable = ("is_authorized",)
    search_fields = ("space__name",)


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = (
        "public_reference",
        "space",
        "customer_name",
        "arrival_at",
        "departure_at",
        "status",
        "price",
    )
    list_filter = ("status", "space")
    search_fields = ("public_reference", "customer_name", "customer_email")
    readonly_fields = ("public_reference", "created_at")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("reference", "reservation", "kind", "amount", "simulated", "created_at")
    list_filter = ("kind", "simulated")
    readonly_fields = ("reference", "created_at")


@admin.register(SensorEvent)
class SensorEventAdmin(admin.ModelAdmin):
    list_display = ("event_id", "reservation", "space", "event_type", "source", "detected_at")
    list_filter = ("event_type", "source")
    readonly_fields = ("event_id", "detected_at")
