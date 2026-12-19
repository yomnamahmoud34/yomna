from django.db import migrations


SCHOOLS = [
    ("Garden City High School", "nassau", "public_high_school"),
    ("Great Neck South High School", "nassau", "public_high_school"),
    ("Herricks High School", "nassau", "public_high_school"),
    ("Jericho Senior High School", "nassau", "public_high_school"),
    ("Manhasset Secondary School", "nassau", "public_high_school"),
    ("Massapequa High School", "nassau", "public_high_school"),
    ("North Shore Senior High School", "nassau", "public_high_school"),
    (
        "Plainview-Old Bethpage John F. Kennedy High School",
        "nassau",
        "public_high_school",
    ),
    ("Wantagh Senior High School", "nassau", "public_high_school"),
    ("West Hempstead Secondary School", "nassau", "public_high_school"),
    ("Chaminade High School", "nassau", "private_high_school"),
    ("Friends Academy", "nassau", "private_high_school"),
    ("Kellenberg Memorial High School", "nassau", "private_high_school"),
    ("Sacred Heart Academy", "nassau", "private_high_school"),
    ("St. Mary's High School", "nassau", "private_high_school"),
    ("SUNY Old Westbury", "nassau", "university"),
    ("Farmingdale State College", "nassau", "college"),
    ("Commack High School", "suffolk", "public_high_school"),
    ("East Islip High School", "suffolk", "public_high_school"),
    ("Hauppauge High School", "suffolk", "public_high_school"),
    ("Huntington High School", "suffolk", "public_high_school"),
    ("Islip High School", "suffolk", "public_high_school"),
    ("Northport High School", "suffolk", "public_high_school"),
    ("Patchogue-Medford High School", "suffolk", "public_high_school"),
    ("Riverhead High School", "suffolk", "public_high_school"),
    ("Sachem High School North", "suffolk", "public_high_school"),
    ("Shoreham-Wading River High School", "suffolk", "public_high_school"),
    ("Ward Melville High School", "suffolk", "public_high_school"),
    ("West Islip High School", "suffolk", "public_high_school"),
    ("William Floyd High School", "suffolk", "public_high_school"),
    ("St. Anthony's High School", "suffolk", "private_high_school"),
    (
        "St. John the Baptist Diocesan High School",
        "suffolk",
        "private_high_school",
    ),
    ("The Knox School", "suffolk", "private_high_school"),
    ("The Stony Brook School", "suffolk", "private_high_school"),
    ("Ross School", "suffolk", "private_high_school"),
    ("St. Joseph's University, New York", "suffolk", "university"),
]


def add_schools(apps, schema_editor):
    School = apps.get_model("reservations", "School")
    for name, county, institution_type in SCHOOLS:
        School.objects.get_or_create(
            name=name,
            defaults={
                "county": county,
                "institution_type": institution_type,
                "participation_status": "pending",
            },
        )


SAMPLE_SCHOOL_SPACES = [
    ("Oceanside School Outdoor Lot (Sample)", "Oceanside High School", "O-01"),
    ("Lynbrook School Outdoor Lot (Sample)", "Lynbrook Senior High School", "L-01"),
    ("Rockville Centre School Outdoor Lot (Sample)", "South Side High School", "R-01"),
    (
        "East Rockaway School Outdoor Lot (Sample)",
        "East Rockaway Junior-Senior High School",
        "E-01",
    ),
    ("Baldwin School Outdoor Lot (Sample)", "Baldwin Senior High School", "B-01"),
    ("Freeport School Outdoor Lot (Sample)", "Freeport High School", "F-01"),
    (
        "Valley Stream School Outdoor Lot (Sample)",
        "Valley Stream Central High School",
        "V-01",
    ),
]


def associate_sample_spaces(apps, schema_editor):
    School = apps.get_model("reservations", "School")
    ParkingSpace = apps.get_model("reservations", "ParkingSpace")
    for space_name, school_name, space_number in SAMPLE_SCHOOL_SPACES:
        school = School.objects.get(name=school_name)
        ParkingSpace.objects.filter(name=space_name).update(
            school=school,
            space_number=space_number,
        )


SUFFOLK_SAMPLES = [
    (
        "Brentwood School Outdoor Lot (Sample)",
        "Brentwood High School",
        "school_lot",
        "6.00",
        "BR-01",
        40.7812,
        -73.2462,
    ),
    (
        "Smithtown School Outdoor Lot (Sample)",
        "Smithtown High School East",
        "school_lot",
        "7.00",
        "SM-01",
        40.8559,
        -73.2007,
    ),
    (
        "Huntington School Outdoor Lot (Sample)",
        "Huntington High School",
        "school_lot",
        "8.00",
        "HU-01",
        40.8682,
        -73.4257,
    ),
    (
        "Bay Shore School Outdoor Lot (Sample)",
        "Bay Shore High School",
        "school_lot",
        "6.50",
        "BS-01",
        40.7251,
        -73.2454,
    ),
    (
        "Riverhead School Outdoor Lot (Sample)",
        "Riverhead High School",
        "school_lot",
        "5.50",
        "RI-01",
        40.9170,
        -72.6620,
    ),
    (
        "Patchogue School Outdoor Lot (Sample)",
        "Patchogue-Medford High School",
        "school_lot",
        "6.50",
        "PA-01",
        40.7657,
        -73.0151,
    ),
    (
        "Stony Brook University Outdoor Lot (Sample)",
        "Stony Brook University",
        "school_lot",
        "9.00",
        "SB-01",
        40.9257,
        -73.1409,
    ),
    (
        "Brentwood Residential Driveway (Sample)",
        None,
        "driveway",
        "5.00",
        "",
        40.7799,
        -73.2449,
    ),
    (
        "Smithtown Residential Driveway (Sample)",
        None,
        "driveway",
        "6.00",
        "",
        40.8547,
        -73.2021,
    ),
    (
        "Patchogue Residential Driveway (Sample)",
        None,
        "driveway",
        "5.50",
        "",
        40.7645,
        -73.0139,
    ),
    (
        "Riverhead Residential Driveway (Sample)",
        None,
        "driveway",
        "5.00",
        "",
        40.9158,
        -72.6605,
    ),
    (
        "Patchogue Authorized Street Space (Sample)",
        None,
        "street",
        "4.00",
        "",
        40.7668,
        -73.0170,
    ),
]


def add_suffolk_samples(apps, schema_editor):
    School = apps.get_model("reservations", "School")
    ParkingSpace = apps.get_model("reservations", "ParkingSpace")
    neighborhoods = (
        "Brentwood",
        "Smithtown",
        "Huntington",
        "Bay Shore",
        "Riverhead",
        "Patchogue",
        "Stony Brook",
    )
    for (
        name,
        school_name,
        space_type,
        rate,
        number,
        latitude,
        longitude,
    ) in SUFFOLK_SAMPLES:
        school = School.objects.filter(name=school_name).first() if school_name else None
        neighborhood = next(area for area in neighborhoods if name.startswith(area))
        ParkingSpace.objects.get_or_create(
            name=name,
            defaults={
                "address": f"Illustrative area near {neighborhood}, Long Island, NY",
                "school": school,
                "space_number": number,
                "space_type": space_type,
                "hourly_rate": rate,
                "latitude": latitude,
                "longitude": longitude,
                "is_sample": True,
                "is_active": True,
            },
        )


class Migration(migrations.Migration):
    dependencies = [
        ("reservations", "0009_late_extension_checkout_window"),
    ]

    operations = [
        migrations.RunPython(add_schools, migrations.RunPython.noop),
        migrations.RunPython(add_suffolk_samples, migrations.RunPython.noop),
        migrations.RunPython(associate_sample_spaces, migrations.RunPython.noop),
    ]
