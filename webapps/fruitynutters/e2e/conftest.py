"""Fixtures for the on-demand browser tests (``pytest -m e2e``)."""

import os

import pytest

# Playwright's sync API keeps an event loop running on the test thread, which
# makes Django refuse ORM calls from the test body. The tests only touch the
# ORM to seed data and read results, so the guard is safe to lift here.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")


@pytest.fixture
def browser_problems(page):
    """Collect JavaScript errors and failed requests seen during the test.

    A missing static file or a script error would otherwise go unnoticed:
    the page still renders, it just stops behaving.
    """
    problems = []
    page.on("pageerror", lambda exc: problems.append(f"JS error: {exc}"))
    page.on(
        "response",
        lambda r: r.status >= 400 and problems.append(f"HTTP {r.status}: {r.url}"),
    )
    # Requests cut short by navigating away are reported as aborted; only
    # genuine failures count.
    page.on(
        "requestfailed",
        lambda r: (
            "ERR_ABORTED" not in (r.failure or "")
            and problems.append(f"Request failed: {r.url} ({r.failure})")
        ),
    )
    return problems
