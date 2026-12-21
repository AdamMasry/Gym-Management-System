# Configuration

Settings are read from environment variables. On your own computer they come from a `.env` file that is never committed. On Railway they are set in the web service's Variables tab. This table lists names only. Never put real values in the repository.

| Variable | Required | What it does |
|---|---|---|
| `SECRET_KEY` | On the server | Django secret key. The server refuses to start with the development key when `HTTPS_ONLY` is on. |
| `DEBUG` | No | `True` only on your own computer. |
| `ALLOWED_HOSTS` | On the server | Comma-separated host names the site answers to. |
| `CSRF_TRUSTED_ORIGINS` | If needed | Comma-separated origins for form posts, such as a custom domain. |
| `HTTPS_ONLY` | On the server | `True` turns on secure cookies and the proxy header. |
| `ADMIN_URL` | No | Path of the Django admin site. The default is a long hidden path. |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Yes | PostgreSQL connection. |
| `DB_SSLMODE` | No | SSL mode for the database. Default is `prefer`. |
| `BREVO_API_KEY` | For real email | Without it, emails are printed in the terminal. |
| `DEFAULT_FROM_EMAIL` | With `BREVO_API_KEY` | A sender verified in Brevo. Must not contain `localhost` when a Brevo key is set. |
| `SITE_URL` | Custom domain only | Full address used in email links. Railway's public domain is used when this is empty. |
| `PAYMOB_SECRET_KEY`, `PAYMOB_PUBLIC_KEY`, `PAYMOB_HMAC_SECRET`, `PAYMOB_INTEGRATION_ID` | For card payments | Paymob credentials. Without them the Card option is hidden. |
| `INSTAPAY_NUMBER`, `EWALLET_NUMBER` | For transfers | The numbers shown to members who pay by Instapay or E-Wallet. A method without a number is hidden. |
| `DEMO_PASSWORD` | Seeding only | Password for the demo accounts. Set it only for the session that runs `seed_demo`. |

## Local `.env` example

```
DB_NAME=nabd
DB_USER=nabd
DB_PASSWORD=your-local-password
DB_HOST=localhost
DB_PORT=5432
DEBUG=True
ALLOWED_HOSTS=localhost,127.0.0.1
```

Keep only test keys and fake numbers in a local `.env`. Real values belong in Railway only.
