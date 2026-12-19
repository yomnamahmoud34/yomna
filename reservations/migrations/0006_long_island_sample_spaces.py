from django.db import migrations


SAMPLE_SPACES = [
    ("Oceanside School Outdoor Lot (Sample)", "Oceanside", "school_lot", "8.00", 40.638700, -73.640100),
    ("Oceanside Residential Driveway (Sample)", "Oceanside", "driveway", "6.00", 40.637200, -73.639100),
    ("Lynbrook School Outdoor Lot (Sample)", "Lynbrook", "school_lot", "7.50", 40.654800, -73.671800),
    ("Lynbrook Residential Driveway (Sample)", "Lynbrook", "driveway", "5.50", 40.653500, -73.670500),
    ("Rockville Centre School Outdoor Lot (Sample)", "Rockville Centre", "school_lot", "9.00", 40.658700, -73.641200),
    ("Rockville Centre Residential Driveway (Sample)", "Rockville Centre", "driveway", "7.00", 40.657500, -73.642600),
    ("East Rockaway School Outdoor Lot (Sample)", "East Rockaway", "school_lot", "7.00", 40.642000, -73.669900),
    ("East Rockaway Residential Driveway (Sample)", "East Rockaway", "driveway", "5.00", 40.641100, -73.668400),
    ("Baldwin School Outdoor Lot (Sample)", "Baldwin", "school_lot", "6.50", 40.656500, -73.608700),
    ("Baldwin Residential Driveway (Sample)", "Baldwin", "driveway", "5.00", 40.655200, -73.610100),
    ("Freeport School Outdoor Lot (Sample)", "Freeport", "school_lot", "7.00", 40.657600, -73.583200),
    ("Freeport Residential Driveway (Sample)", "Freeport", "driveway", "5.50", 40.656300, -73.584500),
    ("Freeport Authorized Street Parking (Sample)", "Freeport", "street", "4.00", 40.658100, -73.582400),
    ("Valley Stream School Outdoor Lot (Sample)", "Valley Stream", "school_lot", "7.50", 40.664300, -73.708500),
    ("Valley Stream Residential Driveway (Sample)", "Valley Stream", "driveway", "5.50", 40.663000, -73.707200),
    ("Malverne Residential Driveway (Sample)", "Malverne", "driveway", "5.00", 40.674500, -73.674800),
]


def add_long_island_samples(apps, schema_editor):
    ParkingSpace = apps.get_model("reservations", "ParkingSpace")
    for name, neighborhood, space_type, rate, latitude, longitude in SAMPLE_SPACES:
        ParkingSpace.objects.get_or_create(
            name=name,
            defaults={
                "address": f"Illustrative area near {neighborhood}, Long Island, NY",
                "space_type": space_type,
                "hourly_rate": rate,
                "latitude": latitude,
                "longitude": longitude,
                "is_sample": True,
                "is_active": True,
            },
        )


class Migration(migrations.Migration):
    dependencies = [("reservations", "0005_operator_registration_fields")]

    operations = [
        migrations.RunPython(add_long_island_samples, migrations.RunPython.noop),
    ]
