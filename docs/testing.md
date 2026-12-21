# Testing

Nabd has **538 automated tests**. They run on every push and every pull request, and a pull request cannot be merged until the `test` check is green.

## How to run them

```bash
python manage.py test --noinput
```

Run one app, one file or one test while you work:

```bash
python manage.py test memberships --noinput
python manage.py test memberships.test_payments --noinput
python manage.py test memberships.test_payments.SomeTestClass.test_name --noinput
```

Run only one `manage.py test` at a time on the same database. Two runs at once fight over the same test database.

The tests need PostgreSQL, the same database type that production uses. See "Database setup" in the [README](../README.md).

## Testing approach

| Level | What it checks | Where |
|---|---|---|
| Unit tests | Pure rules with no web request: streak rules, health formulas, badge rules, promo code rules, Paymob signature check | `memberships/test_streaks.py`, `health/tests.py`, `training/test_badges.py`, `memberships/test_paymob.py` |
| Model and service tests | Payment status changes, membership dates, pauses, waitlist promotion, email logging | `memberships/test_payment_status.py`, `memberships/test_pauses.py`, `training/test_waitlist.py`, `notifications/test_emails.py` |
| View and integration tests | A full request through the URL, the permission check, the form and the database | most `test_*.py` files |
| Permission tests | Every role against every protected page: member, trainer, receptionist, admin, visitor | `accounts/test_permissions.py` |
| External service tests | Paymob and Brevo are replaced with fakes. No test calls a real service or sends a real email | `memberships/test_online_payments.py`, `notifications/test_brevo.py` |
| Seed tests | The demo data command creates the right data, touches only demo accounts and sends nothing | `memberships/test_seed_demo.py` |

Rules the team follows:

- A feature PR includes its tests.
- Tests never use the network. Paymob, Brevo and the clock are faked.
- A bug fix adds a test that fails without the fix.
- Migrations are checked in CI with `makemigrations --check --dry-run`, so a forgotten migration fails the build.

## Tests per app

| App | Tests | Files |
|---|---:|---|
| accounts | 71 | registration (16), permissions (23), profiles (17), calendar (4), to-do lists (2), other (9) |
| training | 142 | bookings (28), waitlist (23), classes (20), trainers (20), workout plans (16), messages (9), badges (7), progress and exercises (19) |
| memberships | 236 | online payments (40), promo codes (29), membership actions (27), seed demo (21), payments (20), member-only promo codes (19), pauses (17), front desk (16), plans (16), other (14), payment status (11), paymob (3), transfers (2), streaks (1) |
| health | 37 | calculators, results and weight log |
| notifications | 52 | win-back (26), Brevo client (13), emails and invoice PDF (13) |
| **Total** | **538** | |

## Coverage by feature

| Feature (issue) | Main test files |
|---|---|
| Registration and login (#4) | `accounts/test_registration.py` |
| Roles and permissions (#5, #40) | `accounts/test_permissions.py`, `memberships/test_front_desk.py` |
| Profile editing and user management (#6) | `accounts/test_profiles.py` |
| Membership plans (#7) | `memberships/test_plans.py` |
| Subscribe, renew, freeze (#8) | `memberships/test_membership_actions.py`, `memberships/test_pauses.py` |
| Check-in (#9) | `memberships/test_front_desk.py`, `memberships/tests.py` |
| Payments and invoices (#10, #41) | `memberships/test_payments.py`, `test_payment_status.py`, `test_transfers.py`, `test_online_payments.py`, `test_paymob.py` |
| Promo codes (#11, #46) | `memberships/test_promo_codes.py`, `test_member_promo_codes.py` |
| Admin dashboard (#12) | `memberships/tests.py`, `accounts/tests.py` |
| Class schedule, booking, waitlist (#13, #14, #15) | `training/test_classes.py`, `test_bookings.py`, `test_waitlist.py` |
| Trainer profiles and assignment (#16) | `training/test_trainers.py` |
| Workout plans (#17) | `training/test_workout_plans.py` |
| Progress tracking (#18) | `training/tests.py` |
| Messaging (#43) | `training/test_messages.py` |
| Badges (#44) | `training/test_badges.py` |
| Emails, invoice PDF, win-back (#45) | `notifications/test_emails.py`, `test_brevo.py`, `test_winback.py` |
| Calendar, streaks, to-do (#47) | `accounts/test_calendar.py`, `accounts/test_todos.py`, `memberships/test_streaks.py` |
| Health calculators and weight log (#51) | `health/tests.py` |

## What the tests cover on purpose

- **Permissions:** a member cannot open staff pages, a receptionist cannot open admin-only pages, a visitor is sent to the login page.
- **Money rules:** a membership starts only when a payment is Paid. A failed or rejected payment gives the promo use back. A promo code cannot be used twice or by the wrong member.
- **Paymob:** a webhook with a wrong signature, wrong amount, wrong currency or wrong integration never marks a payment Paid.
- **Abandoned payments:** online payments close after 1 hour and transfers without a screenshot after 24 hours.
- **Booking:** past classes, full classes, overlapping classes, double booking and late cancellation (under 2 hours) are rejected.
- **Streaks:** 2 misses in a row or 3 in a week reset the streak. Frozen days and today are not misses.
- **Emails:** every email is logged as Sent or Failed. A failed send never breaks the payment that caused it.

## Continuous integration

`.github/workflows/ci.yml` runs on every push and pull request:

1. `python manage.py check`
2. `python manage.py makemigrations --check --dry-run`
3. `python manage.py test` on PostgreSQL 17 with Python 3.13

Branch protection on `main` needs the `test` check to pass and one approval from someone who is not the author. More detail: [technical/deployment-and-ci.md](technical/deployment-and-ci.md).

## Manual testing before a release

The live site is checked by hand after each deploy:

1. Log in as a member, a trainer, a receptionist and an admin and open the main pages of each.
2. Subscribe to a plan with each payment method (desk, Instapay or E-Wallet with a screenshot, Paymob test card).
3. Confirm the invoice email shows as Sent in the Send Log (`/emails/log/`).
4. Book a class, fill it, cancel and see the waitlist promote the next member.
