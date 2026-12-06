# DjangoAnimal backend

Python/Django backend for GavMarket. The page designs live in the parent folder
and remain owned by the frontend developer. This repository provides JSON APIs,
database migrations, authentication, protected uploads and the staff admin.
The root `/` has no frontend page yet.

## Run locally (PowerShell)

Use Python 3.12 or newer. The implementation is tested on Python 3.12.14 and
Django 5.2.20; the old scaffold's unverified Django 6.1 comment was replaced.

```powershell
cd C:\Users\valeri\Documents\KostovDjango\DjangoAnimal
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py seed_catalog
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver
```

The `.venv` and local database have already been created in this checkout. If
`python` opens the Microsoft Store, use a working Python executable to create the
environment. Running the existing `.venv\Scripts\python.exe` avoids that alias.
No account passwords, seller applications or public listings are seeded.

- API catalog: `http://127.0.0.1:8000/api/v1/catalog/`
- Public listings: `http://127.0.0.1:8000/api/v1/listings/`
- Staff admin: `http://127.0.0.1:8000/admin/`
- Frontend request shapes and endpoints: [API.md](API.md).
- Original planning review: `../BACKEND_PLAN.md` (outside this Git repository).

`requirements-lock.txt` records the tested environment. `requirements.txt` records
the supported dependency ranges. No Django REST Framework or separate JavaScript
application is required.

## Implemented behavior

- Email/password sessions, CSRF, email verification, password reset/change,
  confirmed email changes, profile/preferences and request throttling.
- Breeder/shelter onboarding, private registration evidence, staff decisions and
  suspension. Only approved sellers can submit complete offers for publication.
- Partial listing drafts, animal identity, parents/litters, ordered photographs,
  health timelines, private evidence, review/version history and availability.
- Public search, filters/facet totals, pagination, similar listings, seller pages,
  upcoming litters, homepage data and editable reference catalogs.
- Favorites, comparison-ready listing fields, follows, saved searches, recent
  views, account badges, notifications, moderated reviews and listing reports.
- Buyer/seller messaging, idempotent retries, unread positions and revocable
  buyer-phone sharing after a seller reply. No public phone/email disclosure.
- Durable notification email queue, daily digest generation and history cleanup.

Staff reviews pending sellers and listings in admin using approve/reject actions;
decisions record reviewer, date and reason. Staff cannot review their own seller
account or offer. Registration evidence and animal evidence have protected
download links. Public photos are served through permission-aware endpoints,
re-encoded to remove metadata; document originals are never public media.

An edit to listing details, evidence, health records or related breeding records
returns affected offers to draft. They must be resubmitted and reviewed. Seller
profile/evidence changes require seller review again; suspension cannot be
removed by the seller. Shelters use adoption pricing. Current product defaults
are four animal photos and a 56-day dog/cat minimum; these are product policies,
not a legal determination. CITES applicability is checked manually by reviewers.

## Scheduled backend jobs

These commands are implemented, but no scheduler has been installed:

```powershell
# Once each morning in Europe/Sofia; queues each search once per local date.
.\.venv\Scripts\python.exe manage.py create_digests
# Every minute; sends up to 100 pending emails per run.
.\.venv\Scripts\python.exe manage.py deliver_notifications
# Daily; expires closed favorites after 60 days and browsing history after 30.
.\.venv\Scripts\python.exe manage.py cleanup_history
```

Queue sends recheck account and search opt-outs and retry provider failures up
to five times. Delivery is at least once: a process crash after SMTP acceptance
and before database commit can cause a duplicate. Run a single delivery worker
with the current SQLite development database. The default email backend prints
messages to the terminal; configure SMTP to send real mail. Auth links point to
the frontend verification/reset routes described in API.md.

## Validation

```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test tests
```

Tests cover actual account flows, CSRF, ownership, private documents, age and
evidence gates, review invalidation, filter/count consistency, query counts,
favorites, phone consent, conversation retries, notifications and moderation.
They use an isolated test database, temporary uploads and in-memory email.

## Deployment and remaining integration

The backend runs locally; deployment and visual integration are separate work.

- Export the environment settings in `.env.example`; files named `.env` are not
  loaded automatically. Production requires `DJANGO_DEBUG=false`, a strong
  `DJANGO_SECRET_KEY`, the public hosts and HTTPS. Configure
  `DJANGO_CSRF_TRUSTED_ORIGINS` only for actual trusted origins.
- Set `FRONTEND_URL`, SMTP backend/host/port/credentials and sender. Supply the
  frontend screens for email verification, reset, email changes and inbox.
- Use a shared Django cache for throttling with multiple workers; configure
  `DJANGO_CACHE_BACKEND` and `DJANGO_CACHE_LOCATION`. The local cache is per process.
- Use a production WSGI/ASGI server, run `collectstatic` and `check --deploy` with
  production environment values. Configure proxy HTTPS detection only for a
  trusted reverse proxy. Back up the database and private upload directory.
- SQLite is the local database. PostgreSQL configuration/driver, deployment
  concurrency checks and operational scheduling remain deployment work.
- Never map `private_media/` to a public web-server alias. Both evidence and
  photos currently use it; serve photos through their API access checks.
- Google/Apple login, browser push, automatic identity/registry checks and
  geolocation/distance are not implemented. They need product choices or external
  credentials. The frontend should hide unavailable controls until wired up.
- The five-step listing UI, seller dashboard, inbox and moderation/reporting
  screens need frontend implementation. Admin supplies staff workflows now.

No checkout, platform payment, courier order or platform reservation exists.
