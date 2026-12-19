from django.db import migrations


SCHOOLS = [
    ("Oceanside High School", "nassau", "public_high_school"),
    ("Lynbrook Senior High School", "nassau", "public_high_school"),
    ("South Side High School", "nassau", "public_high_school"),
    ("Hewlett High School", "nassau", "public_high_school"),
    ("Freeport High School", "nassau", "public_high_school"),
    ("Baldwin Senior High School", "nassau", "public_high_school"),
    ("Malverne Senior High School", "nassau", "public_high_school"),
    ("Valley Stream Central High School", "nassau", "public_high_school"),
    ("East Rockaway Junior-Senior High School", "nassau", "public_high_school"),
    ("Hofstra University", "nassau", "university"),
    ("Molloy University", "nassau", "university"),
    ("Adelphi University", "nassau", "university"),
    ("Nassau Community College", "nassau", "college"),
    ("Long Island University Post", "nassau", "university"),
    ("Brentwood High School", "suffolk", "public_high_school"),
    ("Smithtown High School East", "suffolk", "public_high_school"),
    ("Half Hollow Hills High School East", "suffolk", "public_high_school"),
    ("Longwood High School", "suffolk", "public_high_school"),
    ("Bay Shore High School", "suffolk", "public_high_school"),
    ("Stony Brook University", "suffolk", "university"),
    ("Suffolk County Community College - Ammerman Campus", "suffolk", "college"),
]


def add_school_directory(apps, schema_editor):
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


class Migration(migrations.Migration):
    dependencies = [("reservations", "0007_school_accounts_and_stripe")]

    operations = [
        migrations.RunPython(add_school_directory, migrations.RunPython.noop),
    ]
