# Architecture

Nabd is one Django project (`config`) with five apps. It is a server-rendered site: Django views fill HTML templates, Bootstrap styles them, and a little JavaScript handles the charts, the QR code and the live desk feed.

## Apps

| App | What it owns |
|---|---|
| `accounts` | Users and roles, login and signup, home pages, the admin panel pages, to-do items, the base template and shared CSS |
| `memberships` | Plans, memberships and pauses, promo codes, payments and screenshots, check-in, the front desk, streaks, Paymob |
| `training` | Trainer profiles and assignments, classes, bookings and the waitlist, workout plans, the exercise library, weight and lift logs, messages, badges |
| `health` | Health calculator results, the weight log and the target weight |
| `notifications` | Emails (Brevo), the Send Log, the invoice PDF, win-back emails and their messages |

## Component diagram

```mermaid
flowchart TB
    Browser[Browser: member, trainer, receptionist, admin]

    subgraph Railway[Railway container: Docker and gunicorn]
        URLS[config/urls.py]
        subgraph Django[Django apps]
            ACC[accounts]
            MEM[memberships]
            TRN[training]
            HLT[health]
            NOT[notifications]
        end
        PAY[memberships/payments.py<br/>the only place that changes a payment status]
        STATIC[WhiteNoise: static files]
    end

    DB[(PostgreSQL on Neon)]
    PAYMOB[Paymob: online card payments]
    BREVO[Brevo: email API]

    Browser -->|HTTPS| URLS
    Browser -->|CSS, JS, images| STATIC
    URLS --> ACC
    URLS --> MEM
    URLS --> TRN
    URLS --> HLT
    URLS --> NOT
    MEM --> PAY
    PAY -->|after commit| NOT
    MEM -->|create intention| PAYMOB
    PAYMOB -->|signed webhook and return redirect| MEM
    NOT -->|HTTPS API| BREVO
    ACC --> DB
    MEM --> DB
    TRN --> DB
    HLT --> DB
    NOT --> DB
```

## Deployment diagram

```mermaid
flowchart LR
    Dev[Developer<br/>VS Code, PowerShell] -->|git push, pull request| GH[GitHub repository]
    GH -->|every push and pull request| CI[GitHub Actions<br/>check, makemigrations check, tests<br/>on Postgres 17]
    GH -->|merge to main| RW[Railway<br/>builds the Dockerfile]
    RW -->|start command: migrate, then gunicorn| APP[Live site<br/>Django, 2 gunicorn workers]
    APP --> NEON[(PostgreSQL on Neon)]
    APP --> PM[Paymob]
    APP --> BR[Brevo]
    User[Users' browsers] -->|HTTPS| APP
```

Branch protection on `main` needs the `test` check to pass and one approval from someone other than the author. A new approval is needed when `main` changes.

## A request, step by step

1. The browser sends a request. Railway passes it to gunicorn.
2. `config/urls.py` hands it to the app that owns the path. Every app's `urls.py` is included at the site root.
3. The view is wrapped by `role_required` (or `staff_required`, `admin_required`). A visitor who is not logged in goes to the login page. A user with the wrong role gets a 403 page. Something that belongs to another person gives a 404.
4. The view reads or writes models, and renders a template that extends `base.html`.
5. Anything that changes money goes through `memberships/payments.py`. Anything that sends mail goes through `notifications/emails.py`.

## Design decisions

- **One place for payments.** Only `payments.py` changes `Payment.status`. Views call `start_payment`, `mark_paid`, `mark_failed`, `decide`, `hold_for_admin` and `expire_abandoned`. This keeps the rules (one open payment per member, promo uses given back on failure) in one file and easy to test.
- **Row locks.** The payment functions lock the member row with `select_for_update`, so two clicks or a webhook and a page load at the same time cannot start two memberships.
- **Emails never break a payment.** `emails.send` catches every error, writes the result to the Send Log (Sent or Failed with the error text) and returns. Invoice emails are sent after the database commit (`transaction.on_commit`).
- **Screenshots live in the database.** Railway's disk is not permanent, so `TransferScreenshot` stores the image as bytes.
- **Status is calculated.** A membership's status (Active, Frozen, Expired) comes from its dates, so it cannot get out of step with them.
- **Brevo over HTTPS.** Railway blocks SMTP on the trial plan, so mail goes through Brevo's HTTPS API (`notifications/brevo.py`). Without a key, mail is printed in the terminal.
- **Time.** The site uses `Africa/Cairo`. All "days" in streaks, freezes and win-back rules are Cairo days.
- **Startup checks.** On the server the site refuses to start if the public address would be `localhost`, or if a Brevo key is set but the sender is still the localhost default. A bad setting stops the deploy instead of sending broken emails.

## Management commands

| Command | What it does |
|---|---|
| `python manage.py load_exercises` | Loads the 547-exercise library. Safe to run again. |
| `python manage.py expire_payments` | Closes abandoned payments: online after 1 hour, Instapay or E-Wallet without a screenshot after 24 hours. |
| `python manage.py send_winback_emails` | Sends the ready win-back emails. Can run daily as a Railway cron service. |
| `python manage.py seed_demo --confirm` | Fills a database with demo data (needs `DEMO_PASSWORD`). Without `--confirm` it only prints what it would do. |
