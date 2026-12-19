# Parkingbreeze

A mobile-first Django PWA for finding outdoor parking, reserving a parking
space, finding gas stations, and checking restaurant table availability.
Parking and gas finder listings are clearly marked sample data; map pins use
illustrative Seattle and Nassau/Suffolk County coordinates and are not verified
real locations. Parking spaces and reservations are stored in SQLite. The app
does not offer parking garages.

## Run locally

1. Create and activate a Python virtual environment:

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. Install the project dependencies:

   ```sh
   python -m pip install -r requirements.txt
   ```

3. Start the development server:

   ```sh
   python manage.py migrate
   python manage.py runserver
   ```

4. Open <http://127.0.0.1:8000/>. The service worker and install flow work on
   localhost; deployed installs require HTTPS.

Run the app tests with `python manage.py test`.

## Parking reservation demo

- Reserve a space at <http://127.0.0.1:8000/parking/reserve/>. The price is
  previewed before confirmation and is calculated from the hourly rate and
  selected duration.
- Without Stripe test credentials, confirmations and late-arrival extensions
  use the existing **simulated** payment flow. No card information is requested.
- School parking is locked until a school has approved participation and the
  student's eligibility has been manually verified by an administrator. The
  student must select their school, have a current verification date, and
  register a vehicle. Never approve a school without confirming its
  authorization and parking schedule with the school.
- School lots use individual numbered spaces and only accept reservations
  within an authorized weekly schedule. New operator listings remain inactive
  until reviewed.
- Reservations for the same space cannot overlap. A $5 demo fee extends the
  arrival deadline by 30 minutes. The reservation window shifts to match, and
  the system rejects the extension if it conflicts with another booking.
- Guest booking history is stored in the browser session; signed-in student
  bookings are also linked to their account at
  <http://127.0.0.1:8000/reservations/history/>. It includes actions to
  simulate vehicle arrival and departure. Sensor events are persisted with
  unique event IDs so a future sensor integration can safely retry events.
- Reservation states are Available, Reserved, Occupied, and Late. Late status
  is updated when the history or booking page is loaded after the arrival grace
  period.

The home page includes CARTO map tiles with OpenStreetMap/CARTO attribution,
location search, browser GPS nearby search (within 25 miles of active inventory),
hourly prices, reservation links, and a gas-station finder. Availability
refreshes every 30 seconds; the server checks the selected time, authorized
schedules, and overlapping reservations. If map tiles fail, searchable results
remain available. Search includes Oceanside, Lynbrook, Rockville Centre,
East Rockaway, Baldwin, Freeport, Valley Stream, Malverne, Brentwood, Smithtown,
Huntington, Bay Shore, Riverhead, Patchogue, Stony Brook, and Seattle.
Parking inventory supports outdoor school lots, private residential
driveways, and authorized street parking; parking garages are not offered.
Availability is checked against overlapping reservations for the selected
time. New parking records can be maintained through Django admin; listings
with `is_sample=False` are labeled as location listings rather than sample
data.

The school directory includes public and private high schools, colleges, and
universities in Nassau and Suffolk counties. Directory entries and sample
spaces default to **pending**: they are not participating schools and are not
real parking offers. A verified student account alone is insufficient until
the school and its numbered lot are approved.

Create a trusted Django staff account with `python manage.py createsuperuser`
and use `/admin/` to review participation. Record a school's approval only
after an authorized school representative has confirmed it; then verify each
student and set a future `verified_until` date on their student profile.
Activate only real, authorized inventory with the school's numbered spaces and
weekly schedule. Seeded sample lots must remain illustrative and unapproved.

Parking operators can submit authorized spaces at
<http://127.0.0.1:8000/operators/register/>. Submissions require an
authorization attestation and remain inactive until an administrator reviews
and approves them in Django admin.

On iPhone, open the site in Safari and select **Share → Add to Home Screen**.
On Android, use the browser’s **Install app** prompt or **Add to Home screen**
menu. App-shell assets are cached for repeat visits; live maps and reservations
still need a network connection. This repository provides an installable web
app; App Store / Play Store binaries, signing credentials, and store review
require separate native packaging and release work.

Restaurant table availability is at <http://127.0.0.1:8000/restaurants/> and
continues to use sample Seattle availability.

## Deploy to Render from GitHub

The repository includes a Render Blueprint in `render.yaml`. It creates a
Python web service and linked PostgreSQL database. `build.sh` installs the
requirements and collects compressed static assets; `start.sh` applies database
migrations and starts Gunicorn on Render's assigned port. The production
settings require a database URL, a non-development secret key, and a valid
host. Render's HTTPS proxy is trusted, HTTP is redirected to HTTPS, and session
and CSRF cookies are secured.

1. Push the project, including `render.yaml`, `build.sh`, and `start.sh`, to
   your GitHub repository.
2. Sign in to Render with GitHub and grant access to this repository.
3. In the Render Dashboard choose **New → Blueprint**, select the repository
   and branch, review the services from `render.yaml`, and apply the Blueprint.
   Render generates `DJANGO_SECRET_KEY` and connects `DATABASE_URL` to the
   PostgreSQL database; do not replace either with a value committed to Git.
4. Wait for the build and deploy to finish, then open the web service's
   `onrender.com` URL. Static files are served by WhiteNoise, and migrations
   run before Gunicorn starts.
5. Create a Django admin account using Render's Shell (available on supported
   service plans) with `python manage.py createsuperuser`. No admin password is
   created automatically. Use `/admin/` to approve schools, verify students,
   and activate only authorized real parking inventory.

The Blueprint uses Render's free plans as a low-cost trial starting point.
Render's free PostgreSQL database is temporary and expires; upgrade it to a
paid persistent plan before relying on real reservations or retaining
production data. Check Render's current plan limits and pricing before
publishing. When adding a custom domain, set `DJANGO_ALLOWED_HOSTS` to include
that hostname and `DJANGO_CSRF_TRUSTED_ORIGINS` to its `https://` origin in the
Render Environment page.

Auto-deploy is enabled for pushes to the selected branch. Review Render's
deployment logs if a build fails; common causes are an unavailable database,
missing environment configuration, or static-asset collection errors. Do not
scale to multiple web instances without moving migrations to a single
pre-deploy step.

## Stripe test mode

The optional integration uses Stripe-hosted Checkout and accepts only Stripe
test-mode keys. It never receives or stores raw card numbers. To enable it,
configure both secrets in the server environment:

```sh
export STRIPE_SECRET_KEY=sk_test_...
export STRIPE_WEBHOOK_SECRET=whsec_...
python manage.py runserver
```

In another terminal, forward Stripe test events to
`http://127.0.0.1:8000/payments/stripe/webhook/` (for example with the Stripe
CLI). Configure Checkout events `checkout.session.completed`,
`checkout.session.async_payment_succeeded`, `checkout.session.expired`, and
`checkout.session.async_payment_failed`. Pending reservations are not active
until the signed webhook confirms a matching amount, currency, and payment
reference. Expired and failed checkouts are canceled; unfulfillable paid
checkouts are refunded with an idempotency key.

The application intentionally rejects live Stripe secret keys. Stripe-hosted
Checkout may offer eligible Apple Pay wallet cards on supported devices and
verified domains; wallet and Apple Cash availability is determined by Stripe,
Apple, the account, device, and region. Card brands and payment methods should
not be promised until confirmed in the configured Stripe account. Additional
late-arrival extensions are quoted as a separate $5.00 payment before checkout.

To enable test payments on Render, add `STRIPE_SECRET_KEY` (`sk_test_...`) and
`STRIPE_WEBHOOK_SECRET` (`whsec_...`) under the web service's Environment
settings. Configure the Stripe test-mode webhook to
`https://<your-service>.onrender.com/payments/stripe/webhook/` and subscribe to
the Checkout events listed above. Keep both values in Render's environment
settings only; never put them in GitHub, `render.yaml`, screenshots, or logs.
Leave both unset to retain the simulated-payment flow.

For deployment, set `DJANGO_DEBUG=False`, a unique `DJANGO_SECRET_KEY`,
`DJANGO_ALLOWED_HOSTS`, and `DJANGO_CSRF_TRUSTED_ORIGINS`; terminate HTTPS at
the public edge. Stripe test credentials must remain server-side and must not
be committed. Do not store card details or student identity documents. School
participation and student eligibility are staff-reviewed in Django admin.