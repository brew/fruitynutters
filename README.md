# Fruity Nutters food cooperative

This is an old, old project, running on the Django framework (started in 2008 just as Django version 1.0 was released!), so it's quite crusty. But it handles each member's food order, and makes it marginally easier for the sterling team of volunteers to collate and submit the massive collective order that results.

It now runs on Django 6.0, Python 3.12 and Postgres 15, so it's a little easier to maintain, and I've worked out a few of the most egregious kinks (though I'm sure there are still many horrors within).

So, if you want to run a food coop in _exactly the same way_ we do, then this is the old, crusty codebase for you!

## Requirements

- [uv](https://docs.astral.sh/uv/) for Python dependencies. `uv sync` creates `.venv` with Python 3.12 and everything in `uv.lock`.
- Docker with Compose, for the database, and for running the whole site.

## Docker

A Dockerfile is provided to build the Django app served by gunicorn. This image can be used for deployment with the provided docker-compose.yml file, which includes a Postgres database and nginx proxy server (which also serves the static images).

### Config

Provide the following config settings, either in an `.env` file, or as environmental variables:

```ini
# app
DEBUG=False
INTERNAL_IPS=(127.0.0.1)
ALLOWED_HOSTS=(.mygreatfoodcoopwebsite.org.uk,localhost)
# Public address(es) of the site, with scheme. Needed for admin logins and saves.
# For the dev compose stack use http://localhost:8000
CSRF_TRUSTED_ORIGINS=https://www.mygreatfoodcoopwebsite.org.uk,https://mygreatfoodcoopwebsite.org.uk
DATABASE_URL=postgres://dbuser:secret@db:5432/postgres
SECRET_KEY='so-secret'
EMAIL_URL=smtp://myemailuser:myemailpassword@smtp.example.com:587
DJANGO_ADMINS=Fred Smith:fredsmith@example.com
ORDER_FORM_SEND_EMAIL='mailbot@example.com'
ORDER_FORM_REPLY_TO_EMAIL='friendly_volunteer@example.com'

# Order delivery: 'email' (default, prod) or 'filesystem' (dev — saves
# the PDF to ORDER_DELIVERY_OUTPUT_DIR instead of emailing it).
ORDER_DELIVERY_BACKEND='email'
ORDER_DELIVERY_OUTPUT_DIR=

# db
POSTGRES_PASSWORD=secret
POSTGRES_USER=dbuser
POSTGRES_DB=postgres
```

`SECRET_KEY` signs members' sessions, which is how the site finds their shopping lists. Changing it empties every list in progress.

#### Basic Authentication

The whole website uses basic authentication. Add a .htpasswd file to `/nginx`.

### The database

The docker-compose file defines a Postgres database service. Its data directory is mapped to the host filesystem, relative to the docker-compose file at `./volumes/db`.

### Static assets and media

The Django app's static assets and media files are also mapped to directories in the host filesystem: `./volumes/static` and `./volumes/media`. These are mounted into the Django app and Nginx services. Static assets are generated during startup by the Django app service using `collectstatic`. Nginx will service these static assets directly.

### Production

Ensure there's `.env.prod` file set out as above.

Run:

```sh
docker-compose -f docker-compose.prod.yml --env-file ./.env.prod up --build -d
```

The app container does not apply database migrations when it starts. On a new deployment, and after any update that adds migrations, run them yourself:

```sh
docker-compose -f docker-compose.prod.yml --env-file ./.env.prod run --rm --entrypoint python app manage.py migrate
```

On a new deployment, create the first admin user the same way, with `createsuperuser` in place of `migrate`. The admin is at `/admin/`.

### Development

#### Use Django development server

Use the database in docker-compose.yml:

```sh
docker-compose -f docker-compose.yml up db
```

Start the Django development server, with uv loading the settings from `.env.dev`:

```sh
uv run --env-file .env.dev webapps/manage.py runserver
```

Run this way the app is on your machine, not in the compose network, so `DATABASE_URL` in that file must point at `localhost:5432`, not `db:5432`. Other management commands work the same way, e.g. `uv run --env-file .env.dev webapps/manage.py migrate`.

#### Saving order PDFs to disk instead of emailing them

In dev you usually don't want submitted orders firing off real emails. Set
`ORDER_DELIVERY_BACKEND='filesystem'` and point `ORDER_DELIVERY_OUTPUT_DIR`
at a writable directory. Submitted orders will land there as `.pdf` files
you can open directly. `docker-compose.yml` mounts `./volumes/order-pdfs`
into the app container at `/opt/services/djangoapp/order-pdfs` for this.

#### Use Nginx with development configuration

Ensure nginx config in `docker-compose.yml` points to `nginx.dev` directory.

Start services:

```sh
docker-compose -f docker-compose.yml up db app nginx
```

#### Running tests

```sh
uv run pytest
```

Tests use `fruitynutters.test_settings` — no env setup needed.

#### Browser (end-to-end) tests

`webapps/fruitynutters/e2e/` drives the site in a real browser with Playwright,
covering what the ordinary tests cannot see (the JavaScript):

- a shopper's journey: browse, fill a list, save details, submit, then check
  the order email and its PDF;
- the same with accented, Greek and Cyrillic text and curly quotes;
- an admin editing a page in the rich text editor.

These are skipped by `uv run pytest` and run on demand:

```sh
uv run --group e2e playwright install chromium   # once per machine
uv run --group e2e pytest -m e2e                 # add --headed to watch
```

#### Linting and formatting

Ruff is wired up via the `dev` dependency group. Run `uv run ruff check webapps/`
to lint and `uv run ruff format webapps/` to format. Rule selection and
Django-aware ignores live in `pyproject.toml` under `[tool.ruff]`.
