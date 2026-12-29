"""The rich text editor on the admin's page form, driven in a real browser.

The test client can only confirm the editor's script tags are present. The
editor is an old jQuery plugin whose scripts must load in a particular order
alongside the admin's own jQuery, so it has to be seen working.

Run on demand with ``uv run --group e2e pytest -m e2e``.
"""

import pytest

pytest.importorskip("playwright", reason="install the e2e dependency group")

from django.contrib.auth import get_user_model
from playwright.sync_api import expect

from fruitynutters.catalogue.models import Page

pytestmark = pytest.mark.e2e


def test_admin_can_edit_a_page_in_the_rich_text_editor(
    live_server, page, transactional_db, browser_problems
):
    get_user_model().objects.create_superuser("admin", "admin@example.com", "pw")
    home = Page.objects.create(name="index", title="Home", body="<p>Welcome to the coop</p>")

    page.goto(live_server.url + "/admin/")
    page.get_by_label("Username").fill("admin")
    page.get_by_label("Password").fill("pw")
    page.get_by_role("button", name="Log in").click()

    page.goto(f"{live_server.url}/admin/catalogue/page/{home.id}/change/")

    # The editor replaces the plain textarea with its own toolbar and frame.
    expect(page.locator(".wym_box")).to_be_visible()
    expect(page.locator("#id_body")).to_be_hidden()
    editor = page.frame_locator(".wym_iframe iframe").locator("body")
    expect(editor).to_contain_text("Welcome to the coop")

    editor.locator("p").first.click(position={"x": 1, "y": 4})
    page.keyboard.type("Edited in the browser. ")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".messagelist")).to_contain_text("was changed successfully")

    home.refresh_from_db()
    assert "Edited in the browser. Welcome to the coop" in home.body

    page.goto(live_server.url + "/")
    expect(page.locator("#main_content")).to_contain_text(
        "Edited in the browser. Welcome to the coop"
    )
    assert browser_problems == []
