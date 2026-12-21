# Deployment and CI/CD

## Pipeline

1. A developer works on a branch and opens a pull request.
2. **GitHub Actions** (`.github/workflows/ci.yml`) runs on every push and pull request. It starts a PostgreSQL 17 service, installs the requirements on Python 3.13, then runs:
   - `python manage.py check`
   - `python manage.py makemigrations --check --dry-run` (fails if a model change has no migration)
   - `python manage.py test`
3. Branch protection on `main` needs the `test` check to be green and one approval from a person who is not the author. A new commit on the branch removes old approvals.
4. When the pull request is merged into `main`, **Railway** builds the `Dockerfile` and deploys it.
5. The container's start command runs `python manage.py migrate --noinput` first, then starts gunicorn with 2 workers. Every deploy therefore applies new migrations before the site takes requests.

## Dockerfile

- Base image `python:3.13-slim`, requirements installed with pip.
- `collectstatic` runs at build time, and WhiteNoise serves the static files.
- The app runs as a non-root user.

## Live environment

| Part | Where |
|---|---|
| Web app | Railway, built from `main` |
| Database | PostgreSQL on Neon (an external managed database, set through the `DB_*` variables) |
| Email | Brevo HTTPS API, sender verified in Brevo |
| Online card payments | Paymob, test mode, EGP |
| Live address | https://gym-management-system-production-6703d0c7.up.railway.app |

## Setting up Paymob and Brevo

- **Paymob:** the site sends the webhook and return URLs with every payment intention, so the dashboard callback only acts as a fallback. The webhook is `/payments/online/webhook/` and the return page is `/payments/online/return/`, both at the site root. The webhook is accepted only with a valid HMAC signature, and the amount, currency and integration ID must match the payment.
- **Brevo:** create a transactional-email-only API key, verify the sender address, and set `BREVO_API_KEY` and `DEFAULT_FROM_EMAIL` on the web service. If Brevo answers 401 with "unrecognised IP address", turn off IP blocking for API keys in Brevo (Settings, Security, Authorized IPs), because Railway's outgoing address can change.

## Rolling back

Railway keeps old deployments. Open the web service, then Deployments, and redeploy an earlier one. Migrations are not undone by this, so a model change that must be reverted needs a new migration through a normal pull request.

## Known limits

- The email sender is a university address. Delivery depends on the receiving mail server, and some mail may land in spam until a domain with its own DKIM records is used.
- The Railway trial has a time and credit limit.
