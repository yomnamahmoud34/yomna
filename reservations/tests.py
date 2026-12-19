from datetime import datetime, time, timedelta
from decimal import Decimal
import uuid
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
import stripe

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
    ARRIVAL_GRACE_PERIOD,
    LATE_EXTENSION_DURATION,
    LATE_EXTENSION_FEE,
    calculate_reservation_price,
    create_reservation,
    is_available_for_interval,
    prepare_late_extension_payment,
    process_simulated_detection,
)


class HomePageTests(TestCase):
    def test_homepage_shows_sample_parking_spots(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Oceanside School Outdoor Lot")
        self.assertContains(response, "Lynbrook Residential Driveway")
        gas_response = self.client.get(
            reverse("home"),
            {"category": "gas", "location": "Long Island"},
        )
        self.assertContains(gas_response, "Oceanside Fuel Stop")

    def test_existing_seattle_locations_remain_searchable(self):
        response = self.client.get(reverse("home"), {"location": "Seattle"})

        self.assertContains(response, "Seattle School Outdoor Lot")
        self.assertContains(response, "Pike Street Parking")

    def test_location_search_filters_sample_spots(self):
        response = self.client.get(reverse("home"), {"location": "pike"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Pike Street Parking")
        self.assertNotContains(response, "Seattle School Outdoor Lot")

    def test_search_keeps_selected_times(self):
        response = self.client.get(
            reverse("home"),
            {
                "location": "Seattle",
                "arrival": "2026-12-20T09:00",
                "departure": "2026-12-20T17:00",
            },
        )

        self.assertContains(response, 'value="2026-12-20T09:00"')
        self.assertContains(response, 'value="2026-12-20T17:00"')

    def test_unknown_location_shows_empty_state(self):
        response = self.client.get(reverse("home"), {"location": "Atlantis"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No parking spots found")

    def test_discovery_only_offers_outdoor_and_authorized_parking_types(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, "School outdoor lot")
        self.assertContains(response, "Private residential driveway")
        self.assertContains(response, "Authorized street parking")
        self.assertNotContains(response, "Garage")
        self.assertContains(response, "Sample data")
        self.assertContains(response, "interactive-map")
        self.assertContains(response, "map-locations")
        self.assertContains(response, "map-fallback")
        self.assertContains(response, "OpenStreetMap contributors")
        self.assertContains(response, "CARTO")

    def test_gas_station_search_filters_list_and_map(self):
        response = self.client.get(
            reverse("home"),
            {"category": "gas", "location": "Capitol Hill"},
        )

        self.assertContains(response, "Capitol Hill Fuel")
        self.assertNotContains(response, "Pike &amp; 4th Fuel Stop")
        self.assertContains(response, '"kind": "gas"')
        self.assertContains(response, "Sample data")

    def test_database_managed_real_listing_is_distinguished_from_samples(self):
        ParkingSpace.objects.create(
            name="Verified Driveway Listing",
            address="100 Example Street, Oceanside, Long Island, NY",
            space_type=ParkingSpace.SpaceType.DRIVEWAY,
            hourly_rate=Decimal("12.00"),
            latitude=47.620000,
            longitude=-122.320000,
            is_sample=False,
        )

        response = self.client.get(reverse("home"))

        self.assertContains(response, "Verified Driveway Listing")
        self.assertContains(response, "Location listing")
        self.assertContains(response, "Sample data")
        verified_listing = next(
            spot
            for spot in response.context["spots"]
            if spot["name"] == "Verified Driveway Listing"
        )
        self.assertFalse(verified_listing["is_sample"])

    def test_selected_time_uses_reservation_conflicts_for_availability(self):
        space = ParkingSpace.objects.get(name="Seattle School Outdoor Lot")
        arrival = (timezone.now() + timedelta(days=2)).replace(
            second=0,
            microsecond=0,
        )
        departure = arrival + timedelta(hours=2)
        Reservation.objects.create(
            space=space,
            customer_name="Booked Parker",
            customer_email="booked@example.test",
            arrival_at=arrival,
            departure_at=departure,
            arrival_deadline=arrival + ARRIVAL_GRACE_PERIOD,
            price=Decimal("36.00"),
        )

        response = self.client.get(
            reverse("home"),
            {
                "location": "Seattle",
                "arrival": timezone.localtime(arrival).strftime("%Y-%m-%dT%H:%M"),
                "departure": timezone.localtime(departure).strftime("%Y-%m-%dT%H:%M"),
            },
        )

        self.assertContains(response, "Seattle School Outdoor Lot")
        self.assertContains(response, "Booked")
        school_lot = next(
            spot
            for spot in response.context["spots"]
            if spot["name"] == "Seattle School Outdoor Lot"
        )
        self.assertFalse(school_lot["available"])

    def test_map_center_matches_searched_neighborhood(self):
        response = self.client.get(reverse("home"), {"location": "Rockville Centre"})

        self.assertEqual(
            response.context["map_center"],
            {"latitude": 40.6587, "longitude": -73.6412, "zoom": 14},
        )
        self.assertContains(response, "Rockville Centre School Outdoor Lot")

    def test_operator_listing_requires_authorization_and_stays_pending(self):
        registration_url = reverse("operator_registration")
        data = {
            "operator_name": "Driveway Owner",
            "operator_email": "owner@example.test",
            "name": "Owner's Oceanside Driveway",
            "address": "Oceanside, Long Island, NY",
            "space_type": ParkingSpace.SpaceType.DRIVEWAY,
            "hourly_rate": "8.00",
            "latitude": "40.638700",
            "longitude": "-73.640100",
            "weekdays": [str(timezone.localdate().weekday())],
            "opens_at": "00:00",
            "closes_at": "23:59",
        }

        rejected = self.client.post(registration_url, data)
        self.assertContains(rejected, "I own this space or am authorized")
        self.assertFalse(
            ParkingSpace.objects.filter(name="Owner's Oceanside Driveway").exists()
        )

        data["authorization_confirmed"] = "on"
        response = self.client.post(registration_url, data)

        self.assertRedirects(response, registration_url)
        space = ParkingSpace.objects.get(name="Owner's Oceanside Driveway")
        self.assertTrue(space.authorization_confirmed)
        self.assertFalse(space.is_sample)
        self.assertFalse(space.is_active)
        schedule = ParkingSchedule.objects.get(space=space)
        self.assertEqual(schedule.weekday, timezone.localdate().weekday())
        self.assertTrue(schedule.is_authorized)
        self.assertNotContains(self.client.get(reverse("home")), space.name)

    def test_school_operator_submission_requires_school_number_and_schedule(self):
        school = School.objects.get(name="Oceanside High School")
        registration_url = reverse("operator_registration")
        response = self.client.post(
            registration_url,
            {
                "operator_name": "School Parking Office",
                "operator_email": "parking@school.example.test",
                "name": "Oceanside Operator School Stall",
                "address": "Oceanside, Long Island, NY",
                "school": school.pk,
                "space_number": "O-REAL-01",
                "space_type": ParkingSpace.SpaceType.SCHOOL_LOT,
                "hourly_rate": "8.00",
                "latitude": "40.638700",
                "longitude": "-73.640100",
                "authorization_confirmed": "on",
                "weekdays": ["0", "1"],
                "opens_at": "07:00",
                "closes_at": "18:00",
            },
        )

        self.assertRedirects(response, registration_url)
        space = ParkingSpace.objects.get(name="Oceanside Operator School Stall")
        self.assertEqual(space.school, school)
        self.assertEqual(space.space_number, "O-REAL-01")
        self.assertFalse(space.is_active)
        self.assertEqual(
            set(space.schedules.values_list("weekday", flat=True)),
            {0, 1},
        )

    def test_profile_and_service_worker_support_pwa_installation(self):
        profile_response = self.client.get(reverse("profile"))
        worker_response = self.client.get(reverse("service_worker"))

        self.assertContains(profile_response, "Add to Home Screen")
        self.assertContains(
            profile_response,
            'href="/static/reservations/manifest.json"',
        )
        self.assertEqual(worker_response.status_code, 200)
        self.assertEqual(worker_response["Service-Worker-Allowed"], "/")

    def test_suffolk_samples_and_school_directory_are_available(self):
        response = self.client.get(reverse("home"), {"location": "Brentwood"})

        self.assertContains(response, "Brentwood School Outdoor Lot")
        self.assertContains(response, "Brentwood Residential Driveway")
        self.assertEqual(
            response.context["map_center"],
            {"latitude": 40.7812, "longitude": -73.2462, "zoom": 14},
        )
        self.assertTrue(
            School.objects.filter(
                name="St. Anthony's High School",
                county=School.County.SUFFOLK,
                institution_type=School.InstitutionType.PRIVATE_HIGH_SCHOOL,
            ).exists()
        )

        gas_response = self.client.get(
            reverse("home"),
            {"category": "gas", "location": "Brentwood"},
        )
        self.assertContains(gas_response, "Brentwood Fuel Stop")

    def test_gps_search_centers_map_and_sorts_nearby_inventory(self):
        response = self.client.get(
            reverse("home"),
            {"lat": "40.6387", "lng": "-73.6401"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["nearby_search"])
        self.assertEqual(
            response.context["map_center"],
            {"latitude": 40.6387, "longitude": -73.6401, "zoom": 13},
        )
        self.assertTrue(response.context["spots"])
        self.assertIsNotNone(response.context["spots"][0]["distance_miles"])
        self.assertIn(
            "Brentwood Residential Driveway (Sample)",
            [spot["name"] for spot in response.context["spots"]],
        )
        self.assertContains(response, "mi away")

    def test_gps_search_rejects_out_of_range_coordinates(self):
        response = self.client.get(
            reverse("home"),
            {"lat": "100", "lng": "0"},
        )

        self.assertFalse(response.context["nearby_search"])
        self.assertContains(response, "coordinates were invalid")


class SchoolParkingTests(TestCase):
    def setUp(self):
        self.school = School.objects.get(name="Lynbrook Senior High School")
        self.school.participation_status = School.ParticipationStatus.APPROVED
        self.school.save(update_fields=["participation_status"])
        self.space = ParkingSpace.objects.create(
            name="Lynbrook Verified School Stall",
            address="Illustrative school lot, Lynbrook, Long Island, NY",
            school=self.school,
            space_number="LY-101",
            space_type=ParkingSpace.SpaceType.SCHOOL_LOT,
            hourly_rate=Decimal("8.00"),
            latitude=40.654800,
            longitude=-73.671800,
            is_sample=False,
            is_active=True,
        )
        for weekday in ParkingSchedule.Weekday.values:
            ParkingSchedule.objects.create(
                space=self.space,
                weekday=weekday,
                opens_at=time(0, 0),
                closes_at=time(23, 59),
                is_authorized=True,
            )
        self.user = get_user_model().objects.create_user(
            username="eligible-student",
            password="M0reSecureStudentPassword!",
            email="student@example.test",
        )
        self.profile = StudentProfile.objects.create(
            user=self.user,
            school=self.school,
            school_email="student@school.example.test",
        )
        self.vehicle = Vehicle.objects.create(
            owner=self.user,
            make="Honda",
            model="Civic",
            year=2022,
            license_plate="student-101",
        )
        arrival_date = timezone.localdate() + timedelta(days=4)
        self.arrival = timezone.make_aware(
            datetime.combine(arrival_date, time(12, 0)),
            timezone.get_current_timezone(),
        )
        self.departure = self.arrival + timedelta(hours=2)

    def verify_student(self):
        self.profile.verification_status = StudentProfile.VerificationStatus.VERIFIED
        self.profile.verified_until = timezone.localdate() + timedelta(days=60)
        self.profile.save(update_fields=["verification_status", "verified_until"])

    def test_unverified_student_cannot_reserve_school_parking(self):
        with self.assertRaisesMessage(ValidationError, "current verified eligibility"):
            create_reservation(
                space=self.space,
                customer_name="Test Student",
                customer_email=self.user.email,
                arrival_at=self.arrival,
                departure_at=self.departure,
                user=self.user,
                vehicle=self.vehicle,
            )
        self.assertEqual(Reservation.objects.count(), 0)

    def test_guest_cannot_reserve_school_parking(self):
        with self.assertRaisesMessage(ValidationError, "verified student account"):
            create_reservation(
                space=self.space,
                customer_name="Guest Parker",
                customer_email="guest@example.test",
                arrival_at=self.arrival,
                departure_at=self.departure,
            )

    def test_student_cannot_use_another_users_vehicle(self):
        self.verify_student()
        other_user = get_user_model().objects.create_user(
            username="other-student",
            password="M0reSecureOtherPassword!",
        )
        other_vehicle = Vehicle.objects.create(
            owner=other_user,
            make="Toyota",
            model="Corolla",
            year=2020,
            license_plate="OTHER-101",
        )

        with self.assertRaisesMessage(ValidationError, "one of your vehicles"):
            create_reservation(
                space=self.space,
                customer_name="Test Student",
                customer_email=self.user.email,
                arrival_at=self.arrival,
                departure_at=self.departure,
                user=self.user,
                vehicle=other_vehicle,
            )

    def test_verified_student_of_approved_school_can_reserve_numbered_space(self):
        self.verify_student()

        reservation = create_reservation(
            space=self.space,
            customer_name="Test Student",
            customer_email=self.user.email,
            arrival_at=self.arrival,
            departure_at=self.departure,
            user=self.user,
            vehicle=self.vehicle,
        )

        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertEqual(reservation.user, self.user)
        self.assertEqual(reservation.vehicle, self.vehicle)
        self.assertEqual(reservation.space.space_number, "LY-101")

    def test_student_cannot_book_another_school_or_expired_verification(self):
        self.verify_student()
        other_school = School.objects.get(name="Oceanside High School")
        self.profile.school = other_school
        self.profile.save(update_fields=["school"])

        with self.assertRaisesMessage(ValidationError, "does not match"):
            create_reservation(
                space=self.space,
                customer_name="Test Student",
                customer_email=self.user.email,
                arrival_at=self.arrival,
                departure_at=self.departure,
                user=self.user,
                vehicle=self.vehicle,
            )

        self.profile.school = self.school
        self.profile.verified_until = timezone.localdate() - timedelta(days=1)
        self.profile.save(update_fields=["school", "verified_until"])
        with self.assertRaisesMessage(ValidationError, "current verified eligibility"):
            create_reservation(
                space=self.space,
                customer_name="Test Student",
                customer_email=self.user.email,
                arrival_at=self.arrival,
                departure_at=self.departure,
                user=self.user,
                vehicle=self.vehicle,
            )

    def test_pending_school_participation_blocks_even_a_verified_student(self):
        self.verify_student()
        self.school.participation_status = School.ParticipationStatus.PENDING
        self.school.save(update_fields=["participation_status"])

        with self.assertRaisesMessage(ValidationError, "not currently authorized"):
            create_reservation(
                space=self.space,
                customer_name="Test Student",
                customer_email=self.user.email,
                arrival_at=self.arrival,
                departure_at=self.departure,
                user=self.user,
                vehicle=self.vehicle,
            )

    def test_school_reservation_must_fit_authorized_hours(self):
        self.verify_student()
        self.space.schedules.all().delete()
        for weekday in ParkingSchedule.Weekday.values:
            ParkingSchedule.objects.create(
                space=self.space,
                weekday=weekday,
                opens_at=time(13, 0),
                closes_at=time(18, 0),
                is_authorized=True,
            )

        self.assertFalse(
            is_available_for_interval(self.space, self.arrival, self.departure)
        )
        with self.assertRaisesMessage(ValidationError, "authorized parking schedule"):
            create_reservation(
                space=self.space,
                customer_name="Test Student",
                customer_email=self.user.email,
                arrival_at=self.arrival,
                departure_at=self.departure,
                user=self.user,
                vehicle=self.vehicle,
            )

    def test_availability_endpoint_reports_student_eligibility(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("parking_availability"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        item = next(
            space
            for space in response.json()["spaces"]
            if space["id"] == self.space.pk
        )
        self.assertTrue(item["available"])
        self.assertTrue(item["school_approved"])
        self.assertTrue(item["space_authorized"])
        self.assertFalse(item["can_reserve"])
        self.assertTrue(item["requires_student"])

    def test_real_numbered_spaces_are_unique_but_sample_numbers_do_not_block_them(self):
        school = School.objects.get(name="Oceanside High School")
        real_space = ParkingSpace.objects.create(
            name="Oceanside Real Operator Stall",
            address="Oceanside, NY",
            school=school,
            space_number="O-01",
            space_type=ParkingSpace.SpaceType.SCHOOL_LOT,
            hourly_rate=Decimal("8.00"),
            is_sample=False,
            is_active=False,
        )
        self.assertIsNotNone(real_space.pk)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ParkingSpace.objects.create(
                    name="Oceanside Duplicate Operator Stall",
                    address="Oceanside, NY",
                    school=school,
                    space_number="O-01",
                    space_type=ParkingSpace.SpaceType.SCHOOL_LOT,
                    hourly_rate=Decimal("8.00"),
                    is_sample=False,
                    is_active=False,
                )


class StudentAccountTests(TestCase):
    def test_student_login_returns_to_profile(self):
        user = get_user_model().objects.create_user(
            username="returning-student",
            password="Z8!qR2@vL9#tP4x",
        )

        response = self.client.post(
            reverse("student_login"),
            {
                "username": user.username,
                "password": "Z8!qR2@vL9#tP4x",
            },
        )

        self.assertRedirects(response, reverse("profile"))

    def test_signed_in_student_can_register_and_remove_owned_vehicle(self):
        user = get_user_model().objects.create_user(
            username="vehicle-student",
            password="Z8!qR2@vL9#tP4x",
        )
        self.client.force_login(user)
        response = self.client.post(
            reverse("vehicle_registration"),
            {
                "make": "Honda",
                "model": "Civic",
                "year": 2022,
                "color": "Blue",
                "license_plate": "abC-123",
            },
        )

        self.assertRedirects(response, reverse("profile"))
        vehicle = Vehicle.objects.get(owner=user)
        self.assertEqual(vehicle.license_plate, "ABC-123")
        self.assertRedirects(
            self.client.post(reverse("vehicle_delete", args=[vehicle.pk])),
            reverse("profile"),
        )
        self.assertFalse(Vehicle.objects.filter(pk=vehicle.pk).exists())

    def test_registration_creates_pending_student_profile_and_secure_account(self):
        school = School.objects.get(name="Oceanside High School")
        response = self.client.post(
            reverse("student_register"),
            {
                "username": "new-lynbrook-student",
                "email": "new-student@example.test",
                "school_email": "student@school.example.test",
                "school": school.pk,
                "first_name": "New",
                "last_name": "Student",
                "password1": "Z8!qR2@vL9#tP4x",
                "password2": "Z8!qR2@vL9#tP4x",
            },
        )

        self.assertRedirects(response, reverse("profile"))
        user = get_user_model().objects.get(username="new-lynbrook-student")
        profile = StudentProfile.objects.get(user=user)
        self.assertEqual(profile.school, school)
        self.assertEqual(
            profile.verification_status,
            StudentProfile.VerificationStatus.PENDING,
        )
        self.assertTrue(user.check_password("Z8!qR2@vL9#tP4x"))


class RestaurantSearchTests(TestCase):
    def next_weekday(self, weekday):
        today = timezone.localdate()
        days_ahead = (weekday - today.weekday()) % 7 or 7
        return today + timedelta(days=days_ahead)

    def search(self, date, time, party_size=2, location=""):
        return self.client.get(
            reverse("restaurant_search"),
            {
                "date": date.isoformat(),
                "time": time,
                "party_size": party_size,
                "location": location,
            },
        )

    def test_search_shows_restaurants_with_a_table_for_selected_slot(self):
        response = self.search(self.next_weekday(6), "18:00")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Juniper &amp; Rye")
        self.assertContains(response, "Little Cedar Diner")
        self.assertNotContains(response, "Tide &amp; Thyme")

    def test_search_excludes_closed_days_and_full_slots(self):
        response = self.search(self.next_weekday(6), "19:00")

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No tables available")
        self.assertNotContains(response, "Juniper &amp; Rye")

    def test_search_respects_party_capacity(self):
        response = self.search(self.next_weekday(0), "17:00", party_size=7)

        self.assertContains(response, "Little Cedar Diner")
        self.assertNotContains(response, "Tide &amp; Thyme")

    def test_search_can_filter_by_restaurant_or_neighborhood(self):
        response = self.search(
            self.next_weekday(0),
            "17:00",
            location="Capitol Hill",
        )

        self.assertContains(response, "Little Cedar Diner")
        self.assertNotContains(response, "Tide &amp; Thyme")

    def test_search_rejects_a_past_date(self):
        response = self.search(timezone.localdate() - timedelta(days=1), "18:00")

        self.assertContains(response, "Choose a future date and time.")
        self.assertNotContains(response, "Little Cedar Diner")


@override_settings(STRIPE_SECRET_KEY="", STRIPE_WEBHOOK_SECRET="")
class ParkingReservationTests(TestCase):
    def setUp(self):
        self.space = ParkingSpace.objects.get(name="Pike Street Parking")
        self.arrival = (timezone.now() + timedelta(days=1)).replace(
            second=0,
            microsecond=0,
        )
        self.departure = self.arrival + timedelta(hours=2)

    def as_input(self, value):
        return timezone.localtime(value).strftime("%Y-%m-%dT%H:%M")

    def reservation_form_data(self, **overrides):
        data = {
            "space": self.space.pk,
            "arrival_at": self.as_input(self.arrival),
            "departure_at": self.as_input(self.departure),
            "customer_name": "Test Parker",
            "customer_email": "parker@example.test",
            "action": "preview",
        }
        data.update(overrides)
        return data

    def create_test_reservation(self, space=None, arrival=None, departure=None):
        space = space or self.space
        arrival = arrival or self.arrival
        departure = departure or self.departure
        return Reservation.objects.create(
            space=space,
            customer_name="Test Parker",
            customer_email="parker@example.test",
            arrival_at=arrival,
            departure_at=departure,
            arrival_deadline=arrival + ARRIVAL_GRACE_PERIOD,
            price=calculate_reservation_price(space, arrival, departure),
        )

    def remember(self, reservation):
        session = self.client.session
        session["parkingbreeze_reservations"] = [str(reservation.pk)]
        session.save()

    def test_price_preview_then_confirm_creates_simulated_payment(self):
        preview = self.client.post(
            reverse("reservation_new"),
            self.reservation_form_data(),
        )

        self.assertEqual(preview.status_code, 200)
        self.assertContains(preview, "SPACE AVAILABLE")
        self.assertContains(preview, "$28.00")
        self.assertEqual(Reservation.objects.count(), 0)

        data = self.reservation_form_data(
            action="confirm",
            simulate_payment="on",
        )
        confirmation = self.client.post(reverse("reservation_new"), data)

        self.assertRedirects(confirmation, reverse("reservation_history"))
        reservation = Reservation.objects.get()
        payment = Payment.objects.get(reservation=reservation)
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertEqual(reservation.price, Decimal("28.00"))
        self.assertEqual(payment.amount, Decimal("28.00"))
        self.assertTrue(payment.simulated)
        self.assertContains(self.client.get(reverse("reservation_history")), "Pike Street Parking")
        self.assertEqual(
            self.space.current_status(),
            Reservation.Status.RESERVED,
        )

    def test_booking_rejects_an_overlapping_time(self):
        create_reservation(
            space=self.space,
            customer_name="First Parker",
            customer_email="first@example.test",
            arrival_at=self.arrival,
            departure_at=self.departure,
        )
        response = self.client.post(
            reverse("reservation_new"),
            self.reservation_form_data(),
        )

        self.assertContains(response, "already reserved")
        self.assertEqual(Reservation.objects.count(), 1)

    def test_adjacent_reservations_do_not_overlap(self):
        create_reservation(
            space=self.space,
            customer_name="First Parker",
            customer_email="first@example.test",
            arrival_at=self.arrival,
            departure_at=self.departure,
        )
        next_arrival = self.departure
        next_departure = next_arrival + timedelta(hours=1)

        reservation = create_reservation(
            space=self.space,
            customer_name="Second Parker",
            customer_email="second@example.test",
            arrival_at=next_arrival,
            departure_at=next_departure,
        )

        self.assertEqual(reservation.arrival_at, next_arrival)
        self.assertEqual(Reservation.objects.count(), 2)

    def test_confirmation_requires_simulated_payment_acknowledgement(self):
        response = self.client.post(
            reverse("reservation_new"),
            self.reservation_form_data(action="confirm"),
        )

        self.assertContains(response, "Confirm the simulated payment")
        self.assertEqual(Reservation.objects.count(), 0)

    def test_other_sessions_cannot_view_or_change_a_booking(self):
        reservation = self.create_test_reservation()
        response = self.client.get(reverse("reservation_history"))
        self.assertNotContains(response, reservation.space.name)

        response = self.client.post(
            reverse("reservation_extend", args=[reservation.pk])
        )
        self.assertEqual(response.status_code, 404)

    def test_late_extension_shifts_booking_and_records_fee(self):
        reservation = self.create_test_reservation()
        self.remember(reservation)

        response = self.client.post(
            reverse("reservation_extend", args=[reservation.pk])
        )

        self.assertEqual(response.status_code, 302)
        reservation.refresh_from_db()
        self.assertEqual(
            reservation.arrival_at,
            self.arrival + LATE_EXTENSION_DURATION,
        )
        self.assertEqual(
            reservation.departure_at,
            self.departure + LATE_EXTENSION_DURATION,
        )
        self.assertEqual(reservation.late_extension_count, 1)
        self.assertEqual(
            Payment.objects.get(kind=Payment.Kind.LATE_EXTENSION).amount,
            LATE_EXTENSION_FEE,
        )

    def test_late_extension_from_an_expired_deadline_grants_thirty_minutes(self):
        arrival = timezone.now() - timedelta(minutes=30)
        reservation = self.create_test_reservation(
            arrival=arrival,
            departure=timezone.now() + timedelta(hours=1),
        )
        self.remember(reservation)

        self.client.post(reverse("reservation_extend", args=[reservation.pk]))

        reservation.refresh_from_db()
        self.assertGreaterEqual(
            reservation.arrival_deadline,
            timezone.now() + timedelta(minutes=29),
        )
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)

    def test_late_extension_that_conflicts_is_not_charged(self):
        reservation = self.create_test_reservation()
        self.create_test_reservation(
            arrival=self.departure,
            departure=self.departure + timedelta(hours=1),
        )
        self.remember(reservation)

        response = self.client.post(
            reverse("reservation_extend", args=[reservation.pk])
        )

        self.assertEqual(response.status_code, 302)
        reservation.refresh_from_db()
        self.assertEqual(reservation.arrival_at, self.arrival)
        self.assertEqual(reservation.late_extension_count, 0)
        self.assertEqual(
            Payment.objects.filter(kind=Payment.Kind.LATE_EXTENSION).count(),
            0,
        )
        self.assertContains(self.client.get(reverse("reservation_history")), "overlap")

    def test_expired_arrival_deadline_changes_reservation_to_late(self):
        reservation = self.create_test_reservation(
            arrival=timezone.now() - timedelta(minutes=20),
            departure=timezone.now() + timedelta(hours=1),
        )
        reservation.arrival_deadline = timezone.now() - timedelta(minutes=5)
        reservation.save(update_fields=["arrival_deadline"])
        self.remember(reservation)

        response = self.client.get(reverse("reservation_history"))

        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.LATE)
        self.assertEqual(self.space.current_status(), Reservation.Status.LATE)
        self.assertContains(response, "Late")

    def test_simulated_arrival_and_departure_update_status_and_log_events(self):
        reservation = self.create_test_reservation(
            arrival=timezone.now() - timedelta(minutes=1),
            departure=timezone.now() + timedelta(hours=1),
        )
        self.remember(reservation)

        arrival_response = self.client.post(
            reverse("reservation_arrival", args=[reservation.pk])
        )
        reservation.refresh_from_db()
        self.assertRedirects(arrival_response, reverse("reservation_history"))
        self.assertEqual(reservation.status, Reservation.Status.OCCUPIED)
        self.assertEqual(self.space.current_status(), Reservation.Status.OCCUPIED)

        departure_response = self.client.post(
            reverse("reservation_departure", args=[reservation.pk])
        )
        reservation.refresh_from_db()
        self.assertRedirects(departure_response, reverse("reservation_history"))
        self.assertEqual(reservation.status, Reservation.Status.AVAILABLE)
        self.assertEqual(self.space.current_status(), Reservation.Status.AVAILABLE)
        self.assertEqual(SensorEvent.objects.filter(reservation=reservation).count(), 2)
        self.assertEqual(
            reservation.sensor_events.order_by("event_type").first().source,
            SensorEvent.Source.SIMULATOR,
        )

    def test_sensor_event_ids_are_idempotent(self):
        reservation = self.create_test_reservation(
            arrival=timezone.now() - timedelta(minutes=1),
            departure=timezone.now() + timedelta(hours=1),
        )
        event_id = uuid.uuid4()

        first_event = process_simulated_detection(
            reservation.pk,
            SensorEvent.EventType.ARRIVAL,
            event_id=event_id,
        )
        repeated_event = process_simulated_detection(
            reservation.pk,
            SensorEvent.EventType.ARRIVAL,
            event_id=event_id,
        )

        self.assertEqual(first_event.pk, repeated_event.pk)
        self.assertEqual(SensorEvent.objects.filter(reservation=reservation).count(), 1)


class StripeIntegrationTests(TestCase):
    def setUp(self):
        self.space = ParkingSpace.objects.get(name="Pike Street Parking")
        self.arrival = (timezone.now() + timedelta(days=2)).replace(
            second=0,
            microsecond=0,
        )
        self.departure = self.arrival + timedelta(hours=2)

    def as_input(self, value):
        return timezone.localtime(value).strftime("%Y-%m-%dT%H:%M")

    def create_pending_reservation(self):
        reservation = create_reservation(
            space=self.space,
            customer_name="Stripe Parker",
            customer_email="stripe@example.test",
            arrival_at=self.arrival,
            departure_at=self.departure,
            simulated_payment=False,
        )
        payment = reservation.payments.get(kind=Payment.Kind.RESERVATION)
        payment.stripe_session_id = "cs_test_checkout"
        payment.save(update_fields=["stripe_session_id"])
        return reservation, payment

    def webhook_event(self, payment, event_type="checkout.session.completed", **updates):
        checkout_session = {
            "id": payment.stripe_session_id,
            "payment_status": "paid",
            "amount_total": int(payment.amount * 100),
            "currency": "usd",
            "payment_intent": "pi_test_parking_breeze",
            "metadata": {
                "payment_id": str(payment.pk),
                "reservation_id": str(payment.reservation_id),
            },
        }
        checkout_session.update(updates)
        return {"type": event_type, "data": {"object": checkout_session}}

    @override_settings(
        STRIPE_SECRET_KEY="sk_test_parking_breeze",
        STRIPE_WEBHOOK_SECRET="whsec_parking_breeze",
    )
    @patch("reservations.payments.stripe.checkout.Session.create")
    def test_reservation_uses_hosted_stripe_checkout_without_storing_card_data(
        self,
        create_session,
    ):
        create_session.return_value.id = "cs_test_hosted"
        create_session.return_value.url = "https://checkout.stripe.test/session"
        response = self.client.post(
            reverse("reservation_new"),
            {
                "space": self.space.pk,
                "arrival_at": self.as_input(self.arrival),
                "departure_at": self.as_input(self.departure),
                "customer_name": "Stripe Parker",
                "customer_email": "stripe@example.test",
                "action": "confirm",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "https://checkout.stripe.test/session")
        reservation = Reservation.objects.get()
        payment = reservation.payments.get()
        self.assertEqual(reservation.status, Reservation.Status.PAYMENT_PENDING)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertFalse(payment.simulated)
        self.assertEqual(payment.stripe_session_id, "cs_test_hosted")
        self.assertNotIn("card", [field.name for field in Payment._meta.fields])
        self.assertEqual(
            create_session.call_args.kwargs["payment_method_types"],
            ["card"],
        )

    @override_settings(
        STRIPE_SECRET_KEY="sk_test_parking_breeze",
        STRIPE_WEBHOOK_SECRET="whsec_parking_breeze",
    )
    def test_signed_success_webhook_confirms_reservation_and_is_idempotent(self):
        reservation, payment = self.create_pending_reservation()
        event = self.webhook_event(payment)

        with patch(
            "reservations.views.stripe.Webhook.construct_event",
            return_value=event,
        ):
            first = self.client.post(
                reverse("stripe_webhook"),
                data=b"{}",
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="test-signature",
            )
            duplicate = self.client.post(
                reverse("stripe_webhook"),
                data=b"{}",
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="test-signature",
            )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(duplicate.status_code, 200)
        reservation.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.RESERVED)
        self.assertEqual(payment.status, Payment.Status.SUCCEEDED)
        self.assertEqual(payment.stripe_payment_intent_id, "pi_test_parking_breeze")

    @override_settings(
        STRIPE_SECRET_KEY="sk_test_parking_breeze",
        STRIPE_WEBHOOK_SECRET="whsec_parking_breeze",
    )
    def test_expired_webhook_releases_pending_reservation(self):
        reservation, payment = self.create_pending_reservation()
        event = self.webhook_event(payment, "checkout.session.expired")

        with patch(
            "reservations.views.stripe.Webhook.construct_event",
            return_value=event,
        ):
            response = self.client.post(
                reverse("stripe_webhook"),
                data=b"{}",
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="test-signature",
            )

        self.assertEqual(response.status_code, 200)
        reservation.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CANCELLED)
        self.assertEqual(payment.status, Payment.Status.FAILED)

    @override_settings(
        STRIPE_SECRET_KEY="sk_test_parking_breeze",
        STRIPE_WEBHOOK_SECRET="whsec_parking_breeze",
    )
    def test_invalid_signature_is_rejected(self):
        with patch(
            "reservations.views.stripe.Webhook.construct_event",
            side_effect=stripe.SignatureVerificationError(
                "Invalid signature",
                "bad-signature",
            ),
        ):
            response = self.client.post(
                reverse("stripe_webhook"),
                data=b"{}",
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="bad-signature",
            )

        self.assertEqual(response.status_code, 400)

    @override_settings(
        STRIPE_SECRET_KEY="sk_test_parking_breeze",
        STRIPE_WEBHOOK_SECRET="whsec_parking_breeze",
    )
    @patch("reservations.views.stripe.Refund.create")
    def test_mismatched_paid_checkout_is_refunded_and_canceled(self, create_refund):
        reservation, payment = self.create_pending_reservation()
        event = self.webhook_event(
            payment,
            amount_total=1,
        )

        with patch(
            "reservations.views.stripe.Webhook.construct_event",
            return_value=event,
        ):
            response = self.client.post(
                reverse("stripe_webhook"),
                data=b"{}",
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="test-signature",
            )

        self.assertEqual(response.status_code, 200)
        create_refund.assert_called_once()
        self.assertTrue(create_refund.call_args.kwargs["options"]["idempotency_key"])
        reservation.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CANCELLED)
        self.assertEqual(payment.status, Payment.Status.FAILED)

    @override_settings(
        STRIPE_SECRET_KEY="sk_test_parking_breeze",
        STRIPE_WEBHOOK_SECRET="whsec_parking_breeze",
    )
    @patch("reservations.payments.stripe.checkout.Session.create")
    def test_late_extension_is_charged_as_a_separate_five_dollar_checkout(
        self,
        create_session,
    ):
        create_session.return_value.id = "cs_test_extension"
        create_session.return_value.url = "https://checkout.stripe.test/extension"
        reservation = create_reservation(
            space=self.space,
            customer_name="Stripe Parker",
            customer_email="stripe@example.test",
            arrival_at=self.arrival,
            departure_at=self.departure,
        )
        session = self.client.session
        session["parkingbreeze_reservations"] = [str(reservation.pk)]
        session.save()

        response = self.client.post(
            reverse("reservation_extend", args=[reservation.pk]),
        )

        self.assertEqual(
            response["Location"],
            "https://checkout.stripe.test/extension",
        )
        payment = reservation.payments.get(kind=Payment.Kind.LATE_EXTENSION)
        self.assertEqual(payment.amount, LATE_EXTENSION_FEE)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(
            create_session.call_args.kwargs["line_items"][0]["price_data"]["unit_amount"],
            500,
        )
        reservation.refresh_from_db()
        self.assertEqual(reservation.late_extension_count, 0)

    @override_settings(
        STRIPE_SECRET_KEY="sk_test_parking_breeze",
        STRIPE_WEBHOOK_SECRET="whsec_parking_breeze",
    )
    def test_paid_late_extension_is_applied_only_after_webhook_confirmation(self):
        reservation = create_reservation(
            space=self.space,
            customer_name="Stripe Parker",
            customer_email="stripe@example.test",
            arrival_at=self.arrival,
            departure_at=self.departure,
        )
        payment = prepare_late_extension_payment(reservation.pk)
        payment.stripe_session_id = "cs_test_extension_paid"
        payment.save(update_fields=["stripe_session_id"])
        event = self.webhook_event(payment)

        with patch(
            "reservations.views.stripe.Webhook.construct_event",
            return_value=event,
        ):
            response = self.client.post(
                reverse("stripe_webhook"),
                data=b"{}",
                content_type="application/json",
                HTTP_STRIPE_SIGNATURE="test-signature",
            )

        self.assertEqual(response.status_code, 200)
        reservation.refresh_from_db()
        payment.refresh_from_db()
        self.assertEqual(reservation.late_extension_count, 1)
        self.assertEqual(reservation.arrival_at, self.arrival + LATE_EXTENSION_DURATION)
        self.assertEqual(payment.status, Payment.Status.SUCCEEDED)

    @override_settings(STRIPE_SECRET_KEY="", STRIPE_WEBHOOK_SECRET="")
    def test_reservation_confirmation_remains_simulated_without_stripe(self):
        response = self.client.post(
            reverse("reservation_new"),
            {
                "space": self.space.pk,
                "arrival_at": self.as_input(self.arrival),
                "departure_at": self.as_input(self.departure),
                "customer_name": "Demo Parker",
                "customer_email": "demo@example.test",
                "simulate_payment": "on",
                "action": "confirm",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(Payment.objects.get().simulated)

