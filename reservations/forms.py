from datetime import datetime

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.utils import timezone

from .models import ParkingSpace, ParkingSchedule, School, Vehicle


class ParkingSpaceChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, space):
        labels = [space.name]
        if space.school_id:
            labels.append(space.school.name)
        if space.space_number:
            labels.append(f"Space {space.space_number}")
        return " · ".join(labels)


class RestaurantSearchForm(forms.Form):
    location = forms.CharField(
        required=False,
        max_length=100,
        label="Neighborhood or restaurant",
        widget=forms.TextInput(attrs={"placeholder": "Try Downtown Seattle"}),
    )
    date = forms.DateField(
        label="Date",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    time = forms.TimeField(
        label="Time",
        widget=forms.TimeInput(attrs={"type": "time"}),
    )
    party_size = forms.IntegerField(
        label="Party size",
        min_value=1,
        max_value=8,
        initial=2,
        widget=forms.NumberInput(attrs={"min": 1, "max": 8}),
    )

    def clean(self):
        cleaned_data = super().clean()
        selected_date = cleaned_data.get("date")
        selected_time = cleaned_data.get("time")

        if selected_date and selected_time:
            selected_datetime = timezone.make_aware(
                datetime.combine(selected_date, selected_time),
                timezone.get_current_timezone(),
            )
            if selected_datetime < timezone.localtime():
                self.add_error("time", "Choose a future date and time.")

        return cleaned_data


class ParkingReservationForm(forms.Form):
    space = ParkingSpaceChoiceField(
        queryset=ParkingSpace.objects.none(),
        label="Parking space",
    )
    arrival_at = forms.DateTimeField(
        label="Arrival",
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={"type": "datetime-local"},
        ),
    )
    departure_at = forms.DateTimeField(
        label="Departure",
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M",
            attrs={"type": "datetime-local"},
        ),
    )
    customer_name = forms.CharField(max_length=120, label="Your name")
    customer_email = forms.EmailField(label="Email address")
    simulate_payment = forms.BooleanField(
        required=False,
        label="I understand this is a simulated payment",
    )
    vehicle = forms.ModelChoiceField(
        queryset=Vehicle.objects.none(),
        required=False,
        label="Registered vehicle",
    )

    def __init__(self, *args, **kwargs):
        user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        self.fields["space"].queryset = ParkingSpace.objects.filter(is_active=True)
        if user and user.is_authenticated:
            self.fields["vehicle"].queryset = Vehicle.objects.filter(owner=user)
        else:
            self.fields.pop("vehicle")

    def clean(self):
        cleaned_data = super().clean()
        arrival_at = cleaned_data.get("arrival_at")
        departure_at = cleaned_data.get("departure_at")

        if arrival_at and departure_at:
            if arrival_at <= timezone.now():
                self.add_error("arrival_at", "Choose an arrival time in the future.")
            if departure_at <= arrival_at:
                self.add_error(
                    "departure_at",
                    "Departure must be after arrival.",
                )

        return cleaned_data


class ParkingOperatorRegistrationForm(forms.ModelForm):
    operator_name = forms.CharField(
        max_length=120,
        widget=forms.TextInput(attrs={"autocomplete": "name"}),
    )
    operator_email = forms.EmailField(
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )
    hourly_rate = forms.DecimalField(
        min_value=0.01,
        max_digits=7,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"min": "0.01", "step": "0.01"}),
    )
    latitude = forms.DecimalField(
        min_value=-90,
        max_value=90,
        max_digits=9,
        decimal_places=6,
        widget=forms.NumberInput(attrs={"step": "0.000001"}),
    )
    longitude = forms.DecimalField(
        min_value=-180,
        max_value=180,
        max_digits=9,
        decimal_places=6,
        widget=forms.NumberInput(attrs={"step": "0.000001"}),
    )
    authorization_confirmed = forms.BooleanField(
        required=True,
        label="I own this space or am authorized to offer it for parking.",
    )
    weekdays = forms.MultipleChoiceField(
        choices=ParkingSchedule.Weekday.choices,
        widget=forms.CheckboxSelectMultiple,
        required=True,
        label="Authorized parking days",
    )
    opens_at = forms.TimeField(
        widget=forms.TimeInput(attrs={"type": "time"}),
        label="Opens at",
    )
    closes_at = forms.TimeField(
        widget=forms.TimeInput(attrs={"type": "time"}),
        label="Closes at",
    )

    class Meta:
        model = ParkingSpace
        fields = [
            "operator_name",
            "operator_email",
            "name",
            "address",
            "school",
            "space_number",
            "space_type",
            "hourly_rate",
            "latitude",
            "longitude",
            "authorization_confirmed",
        ]
        labels = {
            "operator_name": "Operator name",
            "operator_email": "Contact email",
            "name": "Parking space name",
            "address": "Street address and neighborhood",
            "school": "School (required for school lots)",
            "space_number": "Numbered parking space",
            "space_type": "Parking type",
            "hourly_rate": "Hourly price ($)",
            "latitude": "Latitude",
            "longitude": "Longitude",
        }
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "organization"}),
            "address": forms.TextInput(attrs={"autocomplete": "street-address"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["latitude"].initial = None
        self.fields["longitude"].initial = None
        self.fields["school"].queryset = School.objects.all()

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("space_type") == ParkingSpace.SpaceType.SCHOOL_LOT:
            if not cleaned_data.get("school"):
                self.add_error("school", "Select the school this lot serves.")
            if not cleaned_data.get("space_number"):
                self.add_error("space_number", "School spaces must have a number.")
        opens_at = cleaned_data.get("opens_at")
        closes_at = cleaned_data.get("closes_at")
        if opens_at and closes_at and closes_at <= opens_at:
            self.add_error("closes_at", "Closing time must be after opening time.")
        return cleaned_data


class StudentRegistrationForm(UserCreationForm):
    email = forms.EmailField()
    school_email = forms.EmailField(label="Student email at your school")
    school = forms.ModelChoiceField(
        queryset=School.objects.all(),
        empty_label="Choose your school",
    )

    class Meta:
        model = get_user_model()
        fields = ["username", "email", "first_name", "last_name"]

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account already uses this email.")
        return email


class VehicleForm(forms.ModelForm):
    year = forms.IntegerField(min_value=1900, max_value=timezone.now().year + 2)

    class Meta:
        model = Vehicle
        fields = ["make", "model", "year", "color", "license_plate"]
        widgets = {
            "license_plate": forms.TextInput(
                attrs={"autocomplete": "off", "autocapitalize": "characters"}
            ),
        }

    def clean_license_plate(self):
        plate = self.cleaned_data["license_plate"].strip().upper()
        duplicates = Vehicle.objects.filter(license_plate=plate)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError("This license plate is already registered.")
        return plate
