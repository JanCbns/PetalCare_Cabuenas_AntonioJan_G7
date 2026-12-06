# 🌱 PetalCare

PetalCare is a web application built with **Python, Django and PostgreSQL (Supabase)** that helps students and hobbyists keep their houseplants healthy by tracking care schedules and showing what care is due.

## Deployment

**Deployment Link:** https://petalcare-cabuenas-antoniojan-g7.onrender.com

**GitHub Repository:** https://github.com/JanCbns/PetalCare_Cabuenas_AntonioJan_G7

> Hosted on Render's free tier. If the site has been idle, the first load can take up to about a minute while the service wakes up.

### Test accounts (test passwords only)
| Role | Username | Password |
|---|---|---|
| Plant Owner | `usertest1` | `user12345678` |
| Administrator | `admintest2` | `admin12345678` |

The Administrator can also open the Django admin site at `/admin/`.

### Deployment steps
1. Added production settings on branch `deploy/production-settings`: WhiteNoise middleware, `STATIC_ROOT` and static file storage, `CSRF_TRUSTED_ORIGINS` read from the environment, and a media route so profile photos are served with `DEBUG=False`.
2. Added `gunicorn` and `whitenoise` to `requirements.txt`.
3. Merged the changes by Pull Request into `develop`, then from `develop` into `main`.
4. Created a **Web Service** on Render from the `main` branch (Python 3.14, free instance).
5. Set the **Build Command**:
   ```
   pip install -r requirements.txt && python manage.py collectstatic --noinput && python manage.py migrate
   ```
6. Set the **Start Command**:
   ```
   gunicorn petalcare.wsgi
   ```
7. Set the environment variables on Render: `PYTHON_VERSION`, `SECRET_KEY`, `DEBUG=False`, `USE_HTTPS=True`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`.
8. Connected the hosted **Supabase PostgreSQL** database (pooler host). Migrations are applied by the build command.
9. Fixed `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` to match the deployed domain, then redeployed.
10. Tested on the live site: HTTPS, CSS, custom 404, both roles, and the core feature.

Known limitation: free hosting does not keep uploaded profile photos permanently (see the SRS, LIM-05).

## Core feature: Plant Care Scheduling and Task Tracking

After registering and logging in, a Plant Owner can:

1. **Add plants** (name, species, location, date acquired, notes) — view, edit and delete them (max 50 per user).
2. **Create care schedules** per plant for **Watering, Fertilizing or Repotting** (one schedule per care type per plant) with a start date/time and an optional repeat interval in days.
3. **Track care tasks.** Every schedule produces a care task. The user marks it **Done** or **Skipped**; recurring schedules automatically create the next task.
4. **See what needs attention** on the dashboard (Total Plants, Due Today, Overdue, Upcoming Care – next 7 tasks).
5. **Review their habits** on the Profile page: care-type breakdown (donut), on-time completion rate (progress ring) and weekly activity (bar chart).

### Business rules
| Rule | Enforced in |
|---|---|
| Max 50 plants per user | `PlantForm.clean` |
| Plant names unique per user (case-insensitive) | Form + DB unique constraint |
| Date acquired cannot be in the future | `PlantForm` |
| One schedule per care type per plant | Form + DB unique constraint |
| Repeat interval is blank (one-time) or 1–365 days | Form + DB check constraint |
| Only one pending task per schedule | DB partial unique constraint |
| Recurring: next due = previous due + interval; occurrences missed while late are recorded as Missed (max 60) | `CareTask.resolve` |
| Only the latest recorded task of a schedule can be undone | `CareTask.reopen` |
| A task can be recorded only once (Done **or** Skipped) | `CareTask.resolve` |
| Deleting a plant removes its schedules and task history | `on_delete=CASCADE` |

**Dashboard definitions.** *Overdue* = pending and due before now. *Due Today* = pending and due later today. *On-time rate* = tasks done on/before their due time ÷ (done + skipped + overdue).

### Roles
| Role | What they can do |
|---|---|
| **Plant Owner** | Registers, manages their own plants/schedules/tasks, dashboard, profile + garden summary. Cannot see other users' records (they get a 404). |
| **Administrator** | Manages users and **care types** via the Django admin; admin dashboard shows system-wide counts. |

## Standard features (still working)
Account registration · Login / Logout · Role-based dashboard · User profile (view/edit, photo upload)

## Project structure
```
accounts/   custom user (roles), registration, login/logout, profile
plants/     Plant model + CRUD
care/       CareType, CareSchedule, CareTask, task actions, analytics
dashboard/  owner and admin dashboards
templates/  base, accounts, plants, care, dashboard, registration
docs/       ERD and completion report
```

## Setup
```bash
git clone https://github.com/JanCbns/PetalCare_Cabuenas_AntonioJan_G7.git
cd PetalCare_Cabuenas_AntonioJan_G7
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
cp .env.example .env              # then fill in your Supabase credentials
python manage.py migrate          # creates tables and seeds the 3 care types
python manage.py createsuperuser  # becomes an Administrator
python manage.py runserver
```
Open http://127.0.0.1:8000/. Register a new account to get a Plant Owner.

`.env` (never committed):
```
SECRET_KEY=...
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
USE_HTTPS=False
DB_NAME=postgres
DB_USER=postgres.<project-ref>
DB_PASSWORD=...
DB_HOST=<pooler-host>.pooler.supabase.com
DB_PORT=5432
```

## Tests
```bash
python manage.py test
```
Runs all Django tests (core feature, standard features, security audit). Tests use your Supabase PostgreSQL connection from `.env`: Django creates a temporary `test_<DB_NAME>` database and deletes it afterwards, so real data is not touched.

Run one area: `python manage.py test care`, `python manage.py test plants`, `python manage.py test petalcare`.

## Hardening (PD3)
- Undo for recorded tasks; missed recurring occurrences are recorded as `Missed` (max 60 per completion).
- Custom 404, 403 and 500 pages. Set `DEBUG=False` in `.env` to see them.
- Server-side validation, ownership checks in every view, CSRF on all POST forms, POST-only actions with confirmation pages.
- `DEBUG`, `SECRET_KEY`, `ALLOWED_HOSTS` and database credentials come from `.env`.

## Git workflow
`main` (stable) ← `develop` (integration) ← `fix/<issue>`, `hardening/<area>`, `test/<area>` branches merged through Pull Requests.
