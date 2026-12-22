# Fruity Nutters food cooperative

This is an old, old project, running on the Django framework (started in 2008 just as Django version 1.0 was released!), so it's quite crusty. But it handles each member's food order, and makes it marginally easier for the sterling team of volunteers to collate and submit the massive collective order that results.

I've updated it to a more recent version of Django, so it's a little easier to maintain, and worked out a few of the most egregious kinks (though I'm sure there are still many horrors within).

So, if you want to run a food coop in _exactly the same way_ we do, then this is the old, crusty codebase for you!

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

### Development

#### Use Django development server

Use the database in docker-compose.yml:

```sh
docker-compose -f docker-compose.yml up db
```

Start the django development server with the `.env.dev` file:

```sh
ENV_PATH=./.env.dev ./webapps/manage.py runserver
```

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

`webapps/fruitynutters/e2e/` drives a shopper's journey in a real browser with
Playwright: browse, fill a list, save details, submit, then check the order
email and its PDF. These are skipped by `uv run pytest` and run on demand:

```sh
uv run --group e2e playwright install chromium   # once per machine
uv run --group e2e pytest -m e2e                 # add --headed to watch
```

#### Linting and formatting

Ruff is wired up via the `dev` dependency group. Run `uv run ruff check webapps/`
to lint and `uv run ruff format webapps/` to format. Rule selection and
Django-aware ignores live in `pyproject.toml` under `[tool.ruff]`.
