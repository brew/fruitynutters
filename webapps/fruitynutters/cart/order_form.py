"""Generate the printable order form PDF that's emailed on checkout.

The table layout mirrors the original pyrtf-ng output: a three-column
grid (No. / Product / Cost) with rows for cart items, bundles, total,
write-ins and virtual-shop items, with the member's name and phone in
the page footer.
"""

from io import BytesIO

from fpdf import FPDF
from fpdf.enums import Align


class OrderForm(FPDF):
    def __init__(self, member_name, member_phone):
        super().__init__(orientation="L", format="A4", unit="mm")
        self.member_name = member_name
        self.member_phone = member_phone
        self.set_margins(left=7, top=2, right=7)
        self.set_auto_page_break(auto=True, margin=12)

    def footer(self):
        self.set_y(-10)
        self.set_font("Helvetica", "B", 12)
        self.cell(
            0,
            6,
            "{0}  {1}".format(self.member_name, self.member_phone),
            align=Align.C,
        )


def _format_money(value):
    try:
        return "{0:.2f}".format(value)
    except (TypeError, ValueError):
        return str(value)


def createOrderForm(cart, member_details):
    """Return a BytesIO containing the rendered order-form PDF."""
    member_name = str(member_details.get("member_name") or "")
    member_phone = str(member_details.get("member_phone") or "")

    pdf = OrderForm(member_name, member_phone)
    pdf.add_page()
    pdf.set_font("Helvetica", size=10)

    with pdf.table(
        col_widths=(10, 55, 15),
        text_align=("CENTER", "LEFT", "RIGHT"),
        headings_style=_heading_style(),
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
                    "{0} x {1}".format(bi.product.order_name, bi.quantity)
                    for bi in cart_item.cart_bundle.cartitem_set.all()
                ]
                if bundle_parts:
                    product_label = "{0}: {1}".format(
                        product_label, ", ".join(bundle_parts)
                    )
            table.row((quantity, product_label, _format_money(cart_item.line_total)))

        table.row(("", "Total cost", _format_money(cart.total)))

        for writein in cart.cartwriteinitem_set.all():
            table.row(("", "{0} -- {1}".format(writein.name, writein.code), ""))

        for virtualshop in cart.cartvirtualshopitem_set.all():
            table.row((str(virtualshop.quantity), "{0} -- VS".format(virtualshop.name), ""))

    buffer = BytesIO(bytes(pdf.output()))
    return buffer


def _heading_style():
    from fpdf.fonts import FontFace

    return FontFace(emphasis="BOLD")
