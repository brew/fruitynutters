"""A shopper's full journey through the site, driven in a real browser.

Covers what the Django test client cannot: the jQuery cart (``fn_cart.js``)
talking to the cart endpoints, and the pages hanging together as a workflow.

Run on demand with ``uv run --group e2e pytest -m e2e``.
"""

import io
import re
from decimal import Decimal

import pytest

pytest.importorskip("playwright", reason="install the e2e dependency group")
pypdf = pytest.importorskip("pypdf", reason="install the e2e dependency group")

from django.core import mail  # noqa: E402
from playwright.sync_api import expect  # noqa: E402

from fruitynutters.cart.models import CartItem, CartWriteinItem  # noqa: E402
from fruitynutters.catalogue.models import Aisle, Item, Page  # noqa: E402

pytestmark = pytest.mark.e2e


def _make_item(aisle, name, price):
    return Item.objects.create(
        name=name,
        order_name=f"{name} (order)",
        sort_name=name,
        aisle=aisle,
        active=True,
        organic=True,
        new_changed=False,
        unit_number=1,
        measure_per_unit=500,
        measure_type="g",
        price=Decimal(price),
    )


@pytest.fixture
def catalogue(transactional_db):
    Page.objects.create(name="index", title="Home", body="<p>Welcome to the coop</p>")
    aisle = Aisle.objects.create(name="Grains", sort_name="grains", active=True)
    return {
        "aisle": aisle,
        "oats": _make_item(aisle, "Oats", "2.50"),
        "rice": _make_item(aisle, "Rice", "1.20"),
        "lentils": _make_item(aisle, "Lentils", "3.00"),
    }


def _ajax_post(page, url_pattern, action):
    """Run ``action`` and return the cart POST it triggers.

    Asserts the request was made by the cart script rather than by a plain
    form submit, so a silently broken ``fn_cart.js`` fails the test.
    """
    with page.expect_response(lambda r: re.search(url_pattern, r.url)) as info:
        action()
    response = info.value
    assert response.request.method == "POST"
    assert response.request.headers.get("x-requested-with") == "XMLHttpRequest"
    assert response.status == 200
    return response


def _add_from_aisle(page, name, quantity):
    row = page.locator("#product_list > li").filter(has_text=name)
    row.locator("input.quantity").fill(str(quantity))
    _ajax_post(page, r"/cart/\d+/add/", row.get_by_role("button", name="Add to list").click)


def test_shopper_can_browse_fill_a_list_and_submit_an_order(
    live_server, page, catalogue, browser_problems
):
    oats, lentils = catalogue["oats"], catalogue["lentils"]
    cart_panel = page.locator("#cart_content")
    cart_lines = cart_panel.locator("ul.shopping_list > li")
    total = cart_panel.locator("#shopping_list_total.top")

    # --- Browse: home page -> aisle list -> aisle -------------------------
    page.goto(live_server.url + "/")
    expect(page.get_by_text("Welcome to the coop")).to_be_visible()

    page.get_by_role("link", name="Go to the aisles list").click()
    expect(cart_panel).to_contain_text("Your list is currently empty")

    page.get_by_role("link", name="Grains").click()
    expect(page).to_have_url(re.compile(rf"/catalogue/aisle/{catalogue['aisle'].id}/$"))
    expect(page.locator("#product_list > li")).to_have_count(3)

    # --- Add items; the cart updates in place without a page load ---------
    _add_from_aisle(page, "Oats", 2)
    expect(total).to_have_text("Total: £5.00")
    _add_from_aisle(page, "Rice", 1)
    _add_from_aisle(page, "Lentils", 1)
    expect(cart_lines).to_have_count(3)
    expect(total).to_have_text("Total: £9.20")
    expect(page).to_have_url(re.compile(r"/catalogue/aisle/\d+/$"))

    # --- Change a quantity; Update only enables once something changed ----
    update_button = cart_panel.get_by_role("button", name="Update")
    expect(update_button).to_be_disabled()
    quantity_box = cart_panel.locator(f"#product_{oats.id}")
    quantity_box.fill("3")
    quantity_box.press("End")  # the script listens for keyup
    expect(update_button).to_be_enabled()
    _ajax_post(page, r"/cart/update/", update_button.click)
    expect(cart_panel.locator(f"#product_{oats.id}")).to_have_value("3")
    expect(total).to_have_text("Total: £11.70")

    # --- Remove an item ---------------------------------------------------
    lentils_line = cart_lines.filter(has_text="Lentils")
    _ajax_post(
        page,
        rf"/cart/{lentils.id}/remove/",
        lentils_line.get_by_title("Remove item from shopping list").click,
    )
    expect(cart_lines).to_have_count(2)
    expect(total).to_have_text("Total: £8.70")

    # --- Add a write-in item ----------------------------------------------
    cart_panel.get_by_role("link", name="Add a custom 'write-in' item").click()
    cart_panel.get_by_label("Description").fill("Fancy miso")
    cart_panel.get_by_label("Code").fill("MS042")
    _ajax_post(
        page,
        r"/cart/addwritein/",
        cart_panel.get_by_role("button", name="Add custom item").click,
    )
    expect(cart_panel.locator(".writein")).to_contain_text("Fancy miso")
    expect(cart_panel.locator(".writein .code")).to_have_text("MS042")
    expect(cart_panel).to_contain_text("The total doesn't include write-in")
    expect(total).to_have_text("Total: £8.70")

    # --- Review: save details, keep shopping, details are remembered ------
    page.get_by_role("button", name="Prepare for submission").click()
    expect(page).to_have_url(re.compile(r"/cart/review/"))
    page.get_by_label("Your name (required)").fill("Alice Smith")
    page.get_by_label("Phone number (required)").fill("01234 567890")
    page.get_by_label("Email (required)").fill("alice@example.com")
    page.get_by_label("Comments box").fill("Please deliver on Wednesday")
    page.get_by_role("button", name="Save details and continue shopping").click()
    expect(page).to_have_url(re.compile(r"/catalogue/aisle/$"))
    expect(cart_lines).to_have_count(3)  # two products and the write-in

    page.get_by_role("button", name="Prepare for submission").click()
    expect(page.get_by_label("Your name (required)")).to_have_value("Alice Smith")
    expect(page.get_by_label("Phone number (required)")).to_have_value("01234 567890")
    expect(page.get_by_label("Email (required)")).to_have_value("alice@example.com")
    expect(page.get_by_label("Comments box")).to_have_value("Please deliver on Wednesday")

    # --- Submit -----------------------------------------------------------
    assert len(mail.outbox) == 0
    page.get_by_role("button", name="Submit your order").click()
    expect(page.locator("#main_content")).to_contain_text("Your order has been submitted!")
    expect(page.locator("#main_content")).to_contain_text("Thank you for your order")
    expect(page.locator("#order_details")).to_have_count(0)
    expect(cart_panel).to_contain_text("Your list is currently empty")
    expect(total).to_have_text("Total: £0")

    # --- The order that reached the coop ----------------------------------
    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.subject == "[FruityNuttersOrder] Alice Smith"
    assert message.to == ["test-coop@example.com", "alice@example.com"]
    assert message.from_email == "test-mailbot@example.com"
    assert "Please deliver on Wednesday" in message.body

    assert len(message.attachments) == 1
    filename, content, mimetype = message.attachments[0]
    assert filename == "alice-smith_order_form.pdf"
    assert mimetype == "application/pdf"

    reader = pypdf.PdfReader(io.BytesIO(content))
    pdf_text = " ".join(" ".join(p.extract_text().split()) for p in reader.pages)
    assert "3 Oats (order) 7.50" in pdf_text
    assert "1 Rice (order) 1.20" in pdf_text
    assert "Lentils" not in pdf_text
    assert "Total cost 8.70" in pdf_text
    assert "Fancy miso -- MS042" in pdf_text
    assert "Alice Smith" in pdf_text

    # Nothing from the submitted order is left behind for the next visit.
    assert CartItem.objects.count() == 0
    assert CartWriteinItem.objects.count() == 0
    assert browser_problems == []
