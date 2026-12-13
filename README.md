# Nabd

Nabd is a gym management system built with Django. Members sign up and log in,
and each account has a role: Admin, Trainer or Member.

## Run locally

1. Clone the repo and go into the folder.
2. Create a virtual environment: `python -m venv venv`
3. Activate it: `venv\Scripts\activate`
4. Install the packages: `pip install -r requirements.txt`
5. Set up PostgreSQL 17 (see "Database setup" below), then create the tables: `python manage.py migrate`
6. Load the exercise library: `python manage.py load_exercises`
7. Create an admin account: `python manage.py createsuperuser`
8. Start the server: `python manage.py runserver`
9. Open http://127.0.0.1:8000

## Database setup (PostgreSQL 17)

The project uses PostgreSQL. Each developer runs their own database on their own computer.

1. Install PostgreSQL 17.
2. Open psql and run these three lines, using your own password:

   ```sql
   CREATE USER nabd WITH PASSWORD 'your-password';
   CREATE DATABASE nabd OWNER nabd;
   ALTER USER nabd CREATEDB;
   ```

3. Create a file called `.env` in the project root. It is not committed to git. Ask Adam for the values. It needs these names: `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`, `DEBUG`, `ALLOWED_HOSTS`.
4. Run `python manage.py migrate`.

Without a `.env` file the site will not run. `CREATEDB` is needed so Django can create a temporary database when running tests.

## Pages

- `/signup/` creates an account. New accounts start as Member.
- `/login/` logs in with email and password.
- `/admin/` is the admin panel for staff accounts.
- `/manage/` is the Nabd admin panel. Only Admin accounts can open it.

## Trainers

Trainers have a profile with a specialty and a bio. An admin assigns one
trainer to each member, and each trainer sees only their own members.

- `/trainers/` lists all trainers. Any logged-in user can open it.
- `/trainers/<id>/` shows a trainer's specialty and bio.
- `/trainers/me/edit/` lets a trainer create or edit their profile.
- `/trainers/me/members/` shows a trainer the members assigned to them.
- `/trainers/assign/` lets an admin assign a trainer to a member. Assigning a
  new trainer replaces the old one.

## Progress and exercises

Members log their body weight and lifts. A lift can use an exercise from the
library or a name the member types.

- `/progress/` shows a member their charts and logbook.
- `/exercises/` lists the library. Any logged-in user can browse it. Only admins can add, edit or hide exercises.
- `/exercises/old-names/` lets an admin match typed lift names to the library.

`python manage.py load_exercises` is safe to run again. It skips exercises that
are already there, so admin changes stay.

## Membership plans

Admins create the plans the gym sells. Members only see plans marked active.

- `/plans/` lists plans. Admins see all plans, members see active ones.
- `/plans/new/` lets an admin add a plan.
- `/plans/<id>/edit/` lets an admin edit a plan.
- `/plans/<id>/delete/` (POST) lets an admin delete a plan.

A plan needs a name, a duration in days and a price greater than zero.

## Permissions

Use `role_required` to limit a view to certain roles. Users who are not logged
in are sent to the login page, and users with another role get a 403 page.

```python
from accounts.permissions import role_required

@role_required(User.Role.ADMIN, User.Role.TRAINER)
def my_view(request): ...
```

Import `User` from `accounts.models` as well.

## Notes for developers

- After pulling changes that touch the models, run `python manage.py migrate`.
- If migrate fails, check that PostgreSQL is running and that the values in your `.env` are correct.
- Pages extend `base.html`. Shared styles are in `accounts/static/css/site.css`.

## Promo codes

Admins can manage promo codes from the admin panel at `/manage/` or directly
at `/promo-codes/`. Each code can provide either a percentage discount or a
fixed amount discount, with an expiry date and a maximum number of uses.
Members can enter an optional promo code when subscribing to a membership plan.
The final amount and discount are saved with the payment and shown on the invoice.

## Credits

Photos from Unsplash.
Exercise data and images from [Free Exercise DB](https://github.com/yuhonas/free-exercise-db), public domain.
