"""Generate the printable order form PDF that's emailed on checkout.

The table layout mirrors the original pyrtf-ng output: a three-column
grid (No. / Product / Cost) with rows for cart items, bundles, total,
write-ins and virtual-shop items, with the member's name and phone in
the page footer.

Text is set in the bundled DejaVu Sans (see ``fonts/``). The PDF standard's
built-in fonts only cover Latin-1, and fpdf2 raises on anything else, which
would stop an order over a curly apostrophe in a name. DejaVu covers Latin,
Greek, Cyrillic and common symbols.

No single font covers every script. fpdf2 silently drops a character the
font lacks (CJK, emoji), which on an order form would lose part of a
write-in without anyone noticing, so each such character is printed as
``MISSING_GLYPH`` instead: the order goes through and the gap is visible.
"""

import logging
from io import BytesIO
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import Align
from fpdf.fonts import FontFace

BOLD = FontFace(emphasis="BOLD")

FONT = "DejaVuSans"
FONT_DIR = Path(__file__).parent / "fonts"

MISSING_GLYPH = "\u25a1"  # WHITE SQUARE, which DejaVu does have

# fontTools narrates every font-subsetting step at INFO; not useful in the
# request log.
logging.getLogger("fontTools").setLevel(logging.WARNING)


class OrderForm(FPDF):
    def __init__(self, member_name, member_phone):
        super().__init__(orientation="P", format="A4", unit="mm")
        self.member_name = member_name
        self.member_phone = member_phone
        self.add_font(FONT, "", FONT_DIR / "DejaVuSans.ttf")
        self.add_font(FONT, "B", FONT_DIR / "DejaVuSans-Bold.ttf")
        self.set_margins(left=20, top=20, right=20)
        self.set_auto_page_break(auto=True, margin=20)

    def printable(self, text, style=""):
        """Return `text` with every character the font lacks made visible."""
        covered = self.fonts[FONT.lower() + style].cmap
        return "".join(c if ord(c) in covered else MISSING_GLYPH for c in str(text))

    def footer(self):
        self.set_y(-10)
        self.set_font(FONT, "B", 12)
        self.cell(
            0,
            6,
            self.printable(f"{self.member_name}  {self.member_phone}", "B"),
            align=Align.C,
        )


def _format_money(value):
    try:
        return f"{value:.2f}"
    except (TypeError, ValueError):
        return str(value)


def createOrderForm(cart, member_details):
    """Return a BytesIO containing the rendered order-form PDF."""
    member_name = str(member_details.get("member_name") or "")
    member_phone = str(member_details.get("member_phone") or "")

    pdf = OrderForm(member_name, member_phone)
    pdf.add_page()
    pdf.set_font(FONT, size=10)

    with pdf.table(
        col_widths=(10, 55, 15),
        text_align=("CENTER", "LEFT", "RIGHT"),
        headings_style=BOLD,
        line_height=5,
    ) as table:
        table.row(("No.", "Product", "Cost"))

        cart_items = cart.cartitem_set.all().order_by(
            "product__picking_order", "product__aisle", "product__sort_name"
        )
        for cart_item in cart_items:
            quantity = "PnM" if cart_item.cart_bundle else str(cart_item.quantity)
            product_label = cart_item.product.order_name
            if cart_item.product.bundle and cart_item.cart_bundle:
                bundle_parts = [
                    f"{bi.product.order_name} x {bi.quantity}"
                    for bi in cart_item.cart_bundle.cartitem_set.all()
                ]
                if bundle_parts:
                    product_label = "{}: {}".format(product_label, ", ".join(bundle_parts))
            table.row((quantity, pdf.printable(product_label), _format_money(cart_item.line_total)))

        table.row(("", "Total cost", _format_money(cart.total)), style=BOLD)

        for writein in cart.cartwriteinitem_set.all():
            table.row(("", pdf.printable(f"{writein.name} -- {writein.code}"), ""))

        for virtualshop in cart.cartvirtualshopitem_set.all():
            table.row((str(virtualshop.quantity), pdf.printable(f"{virtualshop.name} -- VS"), ""))

    buffer = BytesIO(bytes(pdf.output()))
    return buffer
