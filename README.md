# Nabd

A gym management system for members, trainers, receptionists and admins, built with Django and PostgreSQL.

**Live site:** https://gym-management-system-production-6703d0c7.up.railway.app

The site runs in test mode. Card payments use the Paymob test card, so no real money moves. Ask the team for a demo login.

## Contents

- [Overview](#overview)
- [Screenshots](#screenshots)
- [Features](#features)
- [Health calculators](#health-calculators)
- [Emails](#emails)
- [Payments](#payments)
- [Tech stack](#tech-stack)
- [Run locally](#run-locally)
- [Database setup](#database-setup)
- [Run the tests](#run-the-tests)
- [Documentation](#documentation)
- [Project structure](#project-structure)
- [Pages](#pages)
- [Permissions](#permissions)
- [Notes for developers](#notes-for-developers)
- [Team](#team)
- [Credits](#credits)

## Overview

Nabd runs the daily work of a gym in one place: memberships, classes, training plans and progress.
People sign up with an email and a password. Each account has one role.

| Role | What they can do |
|---|---|
| Admin | Manage users, plans, promo codes and the exercise library. Assign trainers to members. See all memberships. Check members in and record payments at the desk. |
| Trainer | Keep a profile. Run weekly classes. Write workout plans, send messages and see health results for their assigned members. |
| Member | Subscribe to a plan and pay. Book classes. Follow a workout plan. Log weight and lifts. Use the health calculator. Message their trainer. |
| Receptionist | Work at the front desk. Check members in, record payments, see all memberships and view plans (read only). |

New accounts start as Member. An admin can change the role later.

A receptionist cannot edit plans, users or promo codes, and cannot open the admin panel.

## Screenshots

![Login page](docs/screenshots/login.png)

![Admin dashboard](docs/screenshots/admin-dashboard.png)

![Front Desk](docs/screenshots/front-desk.png)

![Class schedule](docs/screenshots/class-schedule.png)

![Workout plan](docs/screenshots/workout-plan.png)

![Progress charts](docs/screenshots/progress.png)

![Health calculator result](docs/screenshots/health-result.png)

## Features

**Accounts**

- Sign up and log in with email. Passwords need an uppercase letter, a number and a special character.
- Members, trainers, receptionists and admins each get their own home page and menu.
- Users edit their name, phone and photo. Admins create users, change roles and deactivate accounts.
- Members, trainers and admins see a role calendar on the home page. Trainers and admins keep private to-do lists.

**Memberships and payments**

- Admins create the plans the gym sells. Members only see plans marked active.
- Members subscribe, renew, or freeze a membership for 1 to 30 days. Freezing moves the end date by the same number of days.
- Each subscription or renewal saves a payment with an invoice page. See [Payments](#payments) for the ways to pay.
- A receptionist or an admin can record a payment for a member at the desk. This renews a current membership, or starts a plan for a member who has none or whose membership has expired.
- A promo code takes a percentage or a fixed amount off. Each code has an expiry date and a maximum number of uses. A code can also belong to one member and work once.
- Members earn achievement badges, and see a calendar and a streak of their gym days.

**Check-in**

- A member shows a QR code on their phone. The code works for 10 minutes.
- A receptionist or an admin scans it with the camera, or types the member's ID or email. The page shows if the member may enter and why.
- The receptionist's home page is the Front Desk. It has the check-in box, members who have not paid yet, and a list of today's check-ins and payments that updates by itself.

**Classes**

- Trainers add weekly classes with a day, time, length and capacity.
- Members with an active membership book a date. The site stops double bookings and overlapping classes.
- A full class has a waitlist. When a spot opens, the next member who can take it is booked.

**Training**

- An admin assigns one trainer to each member.
- Trainers write workout plans with exercises, sets and reps for each day.
- A member and their trainer can send each other messages.
- The exercise library has 547 exercises, with search and filters by muscle and equipment.
- Members log body weight and lifts, and see both on charts.

**Other**

- Light and dark themes.
- Pages work on phones.

## Payments

A membership starts only when its payment is Paid. One module, `memberships/payments.py`, is the only place that changes a payment status.

| Method | How it works |
|---|---|
| At the gym | Staff record cash, card or bank transfer at the desk. The payment is Paid at once. |
| Instapay or E-Wallet | The member sends the money, then uploads a screenshot. An admin approves or rejects it on the Pending Payments page. |
| Online card (Paymob) | The member pays on the Paymob page. A signed webhook marks the payment Paid. The site runs in test mode. |

Payments left open are closed by themselves: online after 1 hour, transfers without a screenshot after 24 hours. Run `python manage.py expire_payments` to do it by hand.

The payment diagrams are in [docs/diagrams/README.md](docs/diagrams/README.md#sequence-diagrams).

## Emails

The `notifications` app sends emails through the Brevo HTTPS API.

- Booking, membership and invoice emails. The invoice email has a PDF.
- A motivational win-back email after 7 quiet days.
- A renewal email 30 days after a membership ends, with a 10% member-only code that lasts 30 days.

Admins edit the texts, send win-back emails and read the Send Log from the Emails menu. Without `BREVO_API_KEY` no email is sent and the log shows the attempt.

## Health calculators

Members enter their sex, age, height, weight, activity level and goal.
The site shows their BMI, daily calories, protein and water. Each result is saved with its date.

| Value | How it is worked out |
|---|---|
| BMI | kg / (m x m) |
| BMR | 10 x kg + 6.25 x cm - 5 x age, then + 5 for men or - 161 for women |
| Maintenance calories | BMR x activity (1.2, 1.375, 1.55, 1.725 or 1.9) |
| Daily target | Maintenance, less 500 to lose fat or plus 300 to build muscle |
| Protein | 1.8 g per kg |
| Water | 35 ml per kg |

Limits:

- The daily target never goes below 1200 kcal for women or 1500 kcal for men.
- Members under 18 who pick "lose fat" get no calorie target. They see a message to ask a trainer.
- Members under 18 see their BMI number without a category, because the categories are for adults.

Members also keep a weight log with one entry per day and an optional target weight.
A chart shows their weight over time and a line for the target.
This log is separate from the body weight entries on the My Progress page.

A trainer can view the results and chart of their assigned members, but cannot change them. An admin can view any member.

These are estimates, not medical advice.

## Tech stack

- Python 3.13 and Django 6.1
- PostgreSQL 17, through psycopg 3 (Neon in production)
- Bootstrap 5.3 and Django templates
- Chart.js for the charts
- qrcode to draw the check-in codes, and html5-qrcode to scan them
- Pillow for uploaded photos
- ReportLab for invoice PDFs
- Brevo (email) and Paymob (test card payments)
- WhiteNoise for static files
- python-dotenv for settings in `.env`
- gunicorn and Docker on Railway for the live site
- GitHub Actions for the checks on each push and pull request

## Run locally

The commands are for Windows. You need Python 3.13 and PostgreSQL 17.

1. Clone the repo and go into the folder.
2. Create a virtual environment: `python -m venv venv`
3. Activate it: `venv\Scripts\activate`
4. Install the packages: `pip install -r requirements.txt`
5. Create the database and the `.env` file. See [Database setup](#database-setup).
6. Create the tables: `python manage.py migrate`
7. Load the exercise library: `python manage.py load_exercises`
8. Create an admin account: `python manage.py createsuperuser`
9. Optional: fill the site with fake demo members and payments: `python manage.py seed_demo` (it asks for a demo password and never sends email)
10. Start the server: `python manage.py runserver`
11. Open http://127.0.0.1:8000

`load_exercises` is safe to run again. It skips exercises that are already there, so admin changes stay.

## Database setup

Each developer runs their own PostgreSQL database on their own computer.

1. Install PostgreSQL 17.
2. Open psql and run these three lines, using your own password:

   ```sql
   CREATE USER nabd WITH PASSWORD 'your-password';
   CREATE DATABASE nabd OWNER nabd;
   ALTER USER nabd CREATEDB;
   ```

3. Save these settings as a file named `.env` in the project root. Set `DB_PASSWORD` to the password you chose in step 2.

   ```
   DB_NAME=nabd
   DB_USER=nabd
   DB_PASSWORD=your-local-password
   DB_HOST=localhost
   DB_PORT=5432
   DEBUG=True
   ALLOWED_HOSTS=localhost,127.0.0.1
   ```

   `SECRET_KEY` is optional on your own computer.

   The `.env` file is private and must never be committed.

4. Run `python manage.py migrate`.

The deployed site does not use this file. Its settings live in the host's environment variables, not in the repo.

`CREATEDB` lets Django create a temporary database when it runs the tests.

## Run the tests

```
python manage.py test --noinput
```

There are 538 tests. PostgreSQL must be running. The tests use a temporary database, so your own data is not touched. More in [docs/testing.md](docs/testing.md).

GitHub Actions runs three commands on each push and pull request:

```
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

## Documentation

| Document | What it holds |
|---|---|
| [Software Requirements Specification](docs/SRS.md) | What the system must do, by requirement |
| [Diagrams](docs/diagrams/README.md) | Use case, class, sequence, state and architecture diagrams (draw.io and Mermaid) |
| [Architecture](docs/technical/architecture.md) | Apps, request flow and design decisions |
| [Configuration](docs/technical/configuration.md) | Every environment variable |
| [Deployment and CI](docs/technical/deployment-and-ci.md) | Railway, Docker, GitHub Actions |
| [Testing](docs/testing.md) | Test approach and coverage |
| [Milestones](docs/milestones.md) | Delivery stages and their issues |
| [Scrum notes](docs/scrum-notes/README.md) | One progress note per merged issue |

The backlog is on GitHub: [issues](https://github.com/AdamMasry/Gym-Management-System/issues).

## Project structure

```
config/        settings and the main URL file
accounts/      users, roles, home pages, base template and shared CSS
memberships/   plans, memberships, promo codes, payments, check-in and the front desk
training/      trainers, classes, bookings, workouts, exercises, progress and messages
health/        health calculator and weight log
notifications/ emails, invoice PDF, win-back and the Send Log
docs/          documentation, diagrams, scrum notes and screenshots
```

## Pages

"Everyone" means any user who is logged in. `<id>` is a number.
Pages marked POST only take a form and cannot be opened in the browser.

### Accounts

| URL | Who | What it does |
|---|---|---|
| `/` | Public | Home page. Logged-in users see the one for their role. For a receptionist this is the Front Desk. |
| `/signup/` | Public | Creates an account |
| `/login/` | Public | Logs in with email and password |
| `/logout/` (POST) | Public | Logs out |
| `/profile/` | Everyone | Edits your own name, phone and photo |
| `/manage/` | Admin | Admin panel |
| `/manage/users/` | Admin | Lists users, with a filter by role |
| `/manage/users/new/` | Admin | Adds a user |
| `/manage/users/<id>/` | Admin | Edits a user, their role and status |
| `/todo/add/` (POST) | Trainer, Admin | Adds a private to-do item |
| `/todo/<id>/edit/` | Trainer, Admin | Edits your own to-do item |
| `/todo/<id>/tick/` (POST) | Trainer, Admin | Marks your own to-do item done or open |
| `/todo/<id>/delete/` (POST) | Trainer, Admin | Deletes your own to-do item |

The Django admin site is at the path set in `ADMIN_URL`. Only accounts with staff status can open it. A receptionist always gets a 403 page.

### Memberships and payments

| URL | Who | What it does |
|---|---|---|
| `/plans/` | Everyone | Lists plans. Admins see all of them, others see active ones. |
| `/plans/new/` | Admin | Adds a plan |
| `/plans/<id>/edit/` | Admin | Edits a plan |
| `/plans/<id>/delete/` (POST) | Admin | Deletes a plan that has no members |
| `/promo-codes/` | Admin | Lists promo codes |
| `/promo-codes/new/` | Admin | Adds a promo code |
| `/promo-codes/<id>/edit/` | Admin | Edits a promo code |
| `/memberships/` | Receptionist, Admin | Lists all memberships |
| `/membership/` | Member | Shows your membership |
| `/membership/subscribe/` | Member | Subscribes to a plan, with an optional promo code |
| `/membership/renew/` (POST) | Member | Renews your membership |
| `/membership/freeze/` | Member | Freezes your membership |
| `/payments/` | Member | Lists your payments |
| `/payments/<id>/invoice/` | Member | Shows one of your invoices |
| `/payments/record/` | Receptionist, Admin | Finds a member and records their payment |
| `/payments/<id>/upload/` (POST) | Member | Uploads the screenshot of an Instapay or E-Wallet transfer |
| `/payments/<id>/cancel/` (POST) | Member | Cancels your own open payment |
| `/payments/<id>/screenshot/` | Member, Admin | Shows a transfer screenshot |
| `/payments/pending/` | Admin | Lists transfers waiting for a decision |
| `/payments/<id>/approve/` (POST) | Admin | Approves a transfer |
| `/payments/<id>/reject/` (POST) | Admin | Rejects a transfer |
| `/payments/online/webhook/` (POST) | Paymob | Confirms an online payment, checked by signature |
| `/payments/online/return/` | Everyone | Where Paymob sends the member back |
| `/check-in/` | Receptionist, Admin | Checks members in |
| `/desk/feed/` | Receptionist, Admin | Loads today's check-ins and payments for the Front Desk |
| `/membership/check-in/` | Member | Shows your QR code |
| `/membership/check-in/status/` | Member | Tells the QR page when you are checked in (JSON) |

A plan needs a name, a duration in days and a price greater than zero.
The discount and final amount are saved with the payment and shown on the invoice.

### Emails

| URL | Who | What it does |
|---|---|---|
| `/emails/win-back/` | Admin | Lists members who can get a win-back email |
| `/emails/win-back/send/` (POST) | Admin | Sends the win-back emails |
| `/emails/log/` | Admin | Send Log of every email and its result |
| `/emails/messages/` | Admin | Lists the email texts |
| `/emails/messages/new/` | Admin | Adds a text |
| `/emails/messages/<id>/` | Admin | Edits a text |

### Trainers and messages

| URL | Who | What it does |
|---|---|---|
| `/trainers/` | Everyone | Lists trainers |
| `/trainers/<id>/` | Everyone | Shows a trainer's specialty and bio |
| `/trainers/me/edit/` | Trainer | Creates or edits your profile |
| `/trainers/me/members/` | Trainer | Lists the members assigned to you |
| `/trainers/assign/` | Admin | Assigns a trainer to a member. A new trainer replaces the old one. |
| `/trainers/assign/<id>/remove/` (POST) | Admin | Removes an assignment |
| `/messages/` | Member | Messages with your trainer |
| `/messages/members/<id>/` | Trainer | Messages with an assigned member |

### Classes

| URL | Who | What it does |
|---|---|---|
| `/classes/` | Everyone | Weekly class schedule |
| `/classes/new/` | Trainer | Adds a class |
| `/classes/<id>/edit/` | Trainer | Edits your own class |
| `/classes/<id>/book/` | Member | Books a date |
| `/classes/<id>/waitlist/join/` (POST) | Member | Joins the waitlist |
| `/waitlist/<id>/leave/` (POST) | Member | Leaves the waitlist |
| `/my-bookings/` | Member | Lists your bookings |
| `/bookings/<id>/cancel/` (POST) | Member | Cancels a booking |

### Workouts, progress and exercises

| URL | Who | What it does |
|---|---|---|
| `/workouts/me/` | Member | Shows your workout plan |
| `/workouts/members/<id>/` | Trainer | Lists an assigned member's plans |
| `/workouts/members/<id>/new/` | Trainer | Writes a new plan |
| `/workouts/<id>/edit/` | Trainer | Edits a plan |
| `/workouts/<id>/delete/` (POST) | Trainer | Deletes a plan |
| `/progress/` | Member | Charts and logbook for weight and lifts |
| `/progress/weight/<id>/delete/` (POST) | Member | Deletes your weight entry |
| `/progress/lifts/<id>/delete/` (POST) | Member | Deletes your lift entry |
| `/exercises/` | Everyone | Exercise library. Only admins see hidden exercises. |
| `/exercises/<id>/` | Everyone | Shows one exercise |
| `/exercises/search/` | Member | Searches exercises for the lift form (JSON) |
| `/exercises/new/` | Admin | Adds an exercise |
| `/exercises/<id>/edit/` | Admin | Edits an exercise |
| `/exercises/visibility/` (POST) | Admin | Hides or shows exercises |
| `/exercises/old-names/` | Admin | Matches typed lift names to the library |

A lift can use an exercise from the library or a name the member types.

### Health

| URL | Who | What it does |
|---|---|---|
| `/health/` | Member | Calculator |
| `/health/results/` | Member | Lists your results, newest first |
| `/health/results/<id>/` | Member | Shows one of your results |
| `/health/weight/` | Member | Weight log and chart |
| `/health/weight/target/` (POST) | Member | Sets your target weight |
| `/health/weight/<id>/delete/` (POST) | Member | Deletes your entry |
| `/health/members/<id>/` | Trainer, Admin | Shows a member's latest targets and chart |

## Permissions

Use `role_required` to limit a view to certain roles.
Users who are not logged in go to the login page. Users with another role get a 403 page.

```python
from accounts.models import User
from accounts.permissions import role_required

@role_required(User.Role.ADMIN, User.Role.TRAINER)
def my_view(request): ...
```

There are two shortcuts in the same file. `staff_required` lets in receptionists and admins. `admin_required` lets in admins only.

What a receptionist can open, next to the other roles:

| Pages | Admin | Receptionist | Trainer | Member |
|---|---|---|---|---|
| Check-in, memberships list, Record Payment and the Front Desk list | Yes | Yes | 403 | 403 |
| Plan editing, promo codes, admin panel and user pages | Yes | 403 | 403 | 403 |
| Django admin site | With staff status | 403 | With staff status | With staff status |
| Own profile, and viewing plans, trainers, classes and exercises | Yes | Yes | Yes | Yes |

Opening something that belongs to another person gives a 404.
For example, a trainer gets a 404 for a member who is not assigned to them.

Each new page must be added to a list in `accounts/test_permissions.py`, or the tests fail.

## Notes for developers

- After pulling changes that touch the models, run `python manage.py migrate`.
- If migrate fails, check that PostgreSQL is running and that the values in your `.env` are correct.
- Pages extend `base.html`. Shared styles are in `accounts/static/css/site.css`.
- The site uses Cairo time (`Africa/Cairo`).
- Settings come from environment variables. The full list is in [docs/technical/configuration.md](docs/technical/configuration.md).
- Management commands: `load_exercises`, `expire_payments`, `send_winback_emails`, `seed_demo`.
- Only `memberships/payments.py` may change `Payment.status`.

## Team

- Adam Elmasry (AdamMasry): accounts, roles, setup, deployment, health
- Belal (Belal20006): payments, promo codes, admin dashboard
- Hanin (hanin2375): trainers, workout plans, progress, messaging, badges
- Zeyad (gczeyad): memberships, check-in, emails
- Ahmed Ramadan (Ahmedramadan55677): classes, booking, waitlist, calendar and streaks

## Credits

Photos from Unsplash.
Exercise data and images from [Free Exercise DB](https://github.com/yuhonas/free-exercise-db), public domain.
