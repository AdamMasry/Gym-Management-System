# Deploying Nabd

The app runs as a Docker container behind gunicorn.
The database is a managed PostgreSQL (Neon).
The web service runs on Render.

## What you need

- A Neon project (PostgreSQL) and its connection details.
- A Render account connected to this GitHub repo.

## Environment variables

Set these on the server (Render > Environment).
Never put real values in the repo.

| Name | Value |
|---|---|
| SECRET_KEY | a long random string |
| DEBUG | False |
| HTTPS_ONLY | True |
| ADMIN_URL | a private path ending with a slash |
| DB_HOST | the Neon host |
| DB_NAME | the Neon database name |
| DB_USER | the Neon user |
| DB_PASSWORD | the Neon password |
| DB_PORT | 5432 |
| DB_SSLMODE | require |

Render also sets RENDER_EXTERNAL_HOSTNAME by itself.
The app adds it to ALLOWED_HOSTS and CSRF_TRUSTED_ORIGINS.

## Render service settings

- Type: Web Service
- Runtime: Docker
- Branch: main
- Instance: Free
- Auto deploy: on (every push to main deploys)

The container runs migrations, then starts gunicorn.

## One time setup after the first deploy

Run these on your own computer, pointed at the Neon database.
Set the variables in the same PowerShell window, then run the commands.

```
$env:DB_HOST="your-neon-host"
$env:DB_NAME="your-database"
$env:DB_USER="your-user"
$env:DB_PASSWORD="your-password"
$env:DB_PORT="5432"
$env:DB_SSLMODE="require"
python manage.py load_exercises
python manage.py createsuperuser
```

Close the window afterwards so the password is not kept.

## Notes

- A free Render service sleeps after 15 minutes without traffic.
  The first page load after that is slow.
- Files saved on the server disk, such as uploads, are lost on redeploy.
- A free Neon database sleeps after 5 minutes without traffic.
