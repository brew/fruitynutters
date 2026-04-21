import logging
from smtplib import SMTPException

from django.core.mail import EmailMessage
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.template.defaultfilters import slugify
from django.views.decorators.csrf import csrf_exempt

from fruitynutters.cart.models import Cart
from fruitynutters.cart.order_form import createOrderForm
from fruitynutters.catalogue.models import Item
from fruitynutters.settings import ORDER_FORM_REPLY_TO_EMAIL, ORDER_FORM_SEND_EMAIL
from fruitynutters.util import get_session_cart, isAddressValid

log = logging.getLogger("cart")


def _is_ajax(request):
    """Same semantics as the deprecated-then-removed request.is_ajax()."""
    return request.META.get("HTTP_X_REQUESTED_WITH") == "XMLHttpRequest"


@csrf_exempt
def add_to_cart(request, item_id, quantity=1):
    """Add the item with item_id to the cart associated with the session."""
    if request.method != "POST":
        return HttpResponseForbidden()

    item_to_add = Item.objects.get(id__exact=item_id)
    cart = get_session_cart(request.session)

    if not item_to_add.active or not item_to_add.aisle.active:
        request.notifications.create(
            Cart.CART_ITEM_UNAVAILABLE_ERROR, "cart_error"
        )
    else:
        quantity = int(request.POST.get("quantity", quantity))

        bundle = None
        if request.POST.get("has_bundle", False):
            bundle = [
                (Item.objects.get(id__exact=k.split(":")[1]), int(v))
                for k, v in request.POST.items()
                if k.startswith("bi:") and v != "" and int(v) > 0
            ]
            request.notifications.create(
                Cart.CART_BUNDLE_ADDED_NOTICE, "cart_information"
            )

        cart.add_item(
            chosen_item=item_to_add, number_added=quantity, bundle_items=bundle
        )
        cart.remove_multiple_cart_item(chosen_item_id=item_to_add.id)

    if _is_ajax(request):
        return render(request, "cart.html", {"cart": cart})
    return redirect(request.POST.get("next", "/"))


@csrf_exempt
def add_writein_to_cart(request):
    """Add a write-in item to the cart associated with the session."""
    if request.method != "POST":
        return HttpResponseForbidden()

    cart = get_session_cart(request.session)
    description = request.POST.get("writein_description", "")
    code = request.POST.get("writein_code", "")

    is_valid = True
    if not description:
        is_valid = False
        request.notifications.create("Please add a description.", "writein_error")
    if not code:
        is_valid = False
        request.notifications.create("Please add a product code.", "writein_error")

    if is_valid:
        cart.add_writein_item(name=description, code=code)
        description = ""
        code = ""

    return render(
        request,
        "cart.html",
        {
            "cart": cart,
            "writein_description": description,
            "writein_code": code,
            "show_writein": "True",
        },
    )


@csrf_exempt
def add_virtualshop_item_to_cart(request):
    """Add a virtual shop item to the cart associated with the session."""
    if request.method != "POST":
        return HttpResponseForbidden()

    cart = get_session_cart(request.session)
    description = request.POST.get("virtualshop_description", "")
    quantity = request.POST.get("virtualshop_quantity", "")

    is_valid = True
    if not description:
        is_valid = False
        request.notifications.create("Please add a description.", "cart_error")
    if not quantity:
        is_valid = False
        request.notifications.create("Please add a quantity.", "cart_error")

    if is_valid:
        try:
            quantity = int(quantity)
        except ValueError:
            request.notifications.create("Quantity must be a number.", "cart_error")
            return render(request, "cart.html", {"cart": cart})
        cart.add_virtualshop_item(name=description, quantity=quantity)

    return render(request, "cart.html", {"cart": cart})


@csrf_exempt
def update_cart(request):
    """Update the cart from quantity fields in the POST body."""
    if request.method != "POST":
        return HttpResponseForbidden()

    cart = get_session_cart(request.session)

    try:
        items_to_update = [
            (Item.objects.get(id__exact=k), int(v))
            for k, v in request.POST.items()
            if k.isdigit()
        ]
    except ValueError:
        request.notifications.create(
            Cart.CART_INVALID_UPDATE_NUMBER_ERROR, "cart_error"
        )
        return render(request, "cart.html", {"cart": cart})

    for item_to_update, new_quantity in items_to_update:
        if not item_to_update.has_bundle:
            cart.update_item(item_to_update, new_quantity)
        else:
            request.notifications.create(
                Cart.CART_BUNDLE_UPDATE_WARNING, "cart_warning"
            )

    return render(request, "cart.html", {"cart": cart})


@csrf_exempt
def remove_from_cart(request, item_id):
    if request.method != "POST":
        return HttpResponseForbidden()
    cart = get_session_cart(request.session)
    cart.remove_item(item_id)
    return render(request, "cart.html", {"cart": cart})


@csrf_exempt
def remove_writein_from_cart(request, item_id):
    if request.method != "POST":
        return HttpResponseForbidden()
    cart = get_session_cart(request.session)
    cart.remove_writein_item(item_id)
    return render(request, "cart.html", {"cart": cart})


@csrf_exempt
def remove_virtualshop_item_from_cart(request, item_id):
    if request.method != "POST":
        return HttpResponseForbidden()
    cart = get_session_cart(request.session)
    cart.remove_virtualshop_item(item_id)
    return render(request, "cart.html", {"cart": cart})


@csrf_exempt
def empty_cart(request):
    if request.method != "POST":
        return HttpResponseForbidden()
    cart = get_session_cart(request.session)
    cart.empty()
    return render(request, "cart.html", {"cart": cart})


@csrf_exempt
def review(request):
    """Review the current cart and collect user info."""
    cart = get_session_cart(request.session)
    return render(
        request,
        "review.html",
        {
            "cart": cart,
            "member_name": cart.cart_username,
            "member_email": cart.cart_useremail,
            "member_phone": cart.cart_userphone,
            "order_comments": cart.cart_comment,
        },
    )


@csrf_exempt
def submit(request):
    """Validate and email the cart and member details to the FN team."""
    cart = get_session_cart(request.session)

    member_name = request.POST.get("member_name", "")
    member_phone = request.POST.get("member_phone", "")
    member_email = request.POST.get("member_email", "").strip()
    order_comments = request.POST.get("order_comments", "")

    is_valid = True
    if cart.num_items == 0:
        is_valid = False
        request.notifications.create(
            "There are no items your shopping list!", "error"
        )
    if not member_name:
        is_valid = False
        request.notifications.create("Please enter your name", "error")
    if not member_phone:
        is_valid = False
        request.notifications.create(
            "Please provide a phone number in case we need to contact you",
            "error",
        )
    if not member_email or not isAddressValid(member_email):
        is_valid = False
        request.notifications.create(
            "Please check that your email address is valid", "error"
        )

    if not is_valid:
        return render(
            request,
            "review.html",
            {
                "cart": cart,
                "member_name": member_name,
                "member_email": member_email,
                "member_phone": member_phone,
                "order_comments": order_comments,
            },
        )

    buffer = createOrderForm(cart, request.POST)

    email_to = [ORDER_FORM_REPLY_TO_EMAIL, member_email]
    email_message = "Order attached. \n\n"
    if order_comments:
        email_message += "The order has the following comments:\n"
        email_message += "#####################\n\n"
        email_message += order_comments
        email_message += "\n\n"

    slug_name = slugify(member_name)

    success = False
    try:
        mail = EmailMessage(
            "[FruityNuttersOrder] {0}".format(member_name),
            email_message,
            ORDER_FORM_SEND_EMAIL,
            email_to,
            headers={"Reply-To": ORDER_FORM_REPLY_TO_EMAIL},
        )
        mail.attach(
            "{0}_order_form.pdf".format(slug_name),
            buffer.getvalue(),
            "application/pdf",
        )
        mail.send()
    except SMTPException as e:
        request.notifications.create(
            "There was a problem submitting your order :( . "
            "Please email {0} to let us know what is says here: {1}".format(
                ORDER_FORM_REPLY_TO_EMAIL, str(e)
            ),
            "error",
        )
    else:
        cart.empty()
        cart.delete()
        cart.save()
        success = True
        request.notifications.create(
            "Your order has been submitted! Ta very much!", "success"
        )
    finally:
        buffer.close()

    return render(
        request, "review.html", {"cart": cart, "submit_success": success}
    )


@csrf_exempt
def save_cart_details(request):
    if request.method != "POST":
        return HttpResponseForbidden()

    cart = get_session_cart(request.session)
    cart.cart_comment = request.POST.get("order_comments", "")
    cart.cart_username = request.POST.get("member_name", "")
    cart.cart_useremail = request.POST.get("member_email", "")
    cart.cart_userphone = request.POST.get("member_phone", "")
    cart.save()

    return HttpResponse("Comment saved successfully!", content_type="text/plain")
