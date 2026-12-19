from django.db import migrations, models


def update_sample_locations(apps, schema_editor):
    ParkingSpace = apps.get_model("reservations", "ParkingSpace")
    ParkingSpace.objects.filter(name="Harbor Point Garage").update(
        name="Seattle School Outdoor Lot",
        address="600 4th Avenue, Seattle, WA (sample location)",
        space_type="school_lot",
        latitude=47.603800,
        longitude=-122.329600,
        is_sample=True,
    )
    ParkingSpace.objects.filter(name="Pike Street Parking").update(
        name="Pike Street Parking",
        address="1420 2nd Avenue, Seattle, WA (sample driveway)",
        space_type="driveway",
        latitude=47.608400,
        longitude=-122.338100,
        is_sample=True,
    )
    ParkingSpace.objects.filter(name="Market Street Lot").update(
        name="Market Street Parking",
        address="1901 Western Avenue, Seattle, WA (sample authorized curb)",
        space_type="street",
        latitude=47.610100,
        longitude=-122.343100,
        is_sample=True,
    )
    ParkingSpace.objects.get_or_create(
        name="Capitol Hill School Lot",
        defaults={
            "address": "1120 10th Avenue, Seattle, WA (sample location)",
            "space_type": "school_lot",
            "hourly_rate": "9.50",
            "latitude": 47.611500,
            "longitude": -122.319000,
            "is_sample": True,
            "is_active": True,
        },
    )


class Migration(migrations.Migration):
    dependencies = [("reservations", "0003_parkingspace_reservation_lock_version")]

    operations = [
        migrations.AddField(
            model_name="parkingspace",
            name="space_type",
            field=models.CharField(
                choices=[
                    ("school_lot", "School outdoor lot"),
                    ("driveway", "Private residential driveway"),
                    ("street", "Authorized street parking"),
                ],
                default="school_lot",
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="parkingspace",
            name="latitude",
            field=models.DecimalField(decimal_places=6, default=47.6062, max_digits=9),
        ),
        migrations.AddField(
            model_name="parkingspace",
            name="longitude",
            field=models.DecimalField(decimal_places=6, default=-122.3321, max_digits=9),
        ),
        migrations.AddField(
            model_name="parkingspace",
            name="is_sample",
            field=models.BooleanField(default=True),
        ),
        migrations.RunPython(update_sample_locations, migrations.RunPython.noop),
    ]
