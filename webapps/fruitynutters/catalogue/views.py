from django.contrib.admin.views.decorators import staff_member_required
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404, render

from fruitynutters.catalogue.models import Aisle, Item, Page
from fruitynutters.util import get_session_cart


def info_page(request, page_name):
    page_object = get_object_or_404(Page, name__exact=page_name)
    return render(
        request,
        "info_page.html",
        {"title": page_object.title, "body": page_object.body},
    )


def aisle_index(request):
    aisle_list = Aisle.objects.filter(active=True)
    cart = get_session_cart(request.session)
    response = render(
        request, "aisle_index.html", {"aisle_list": aisle_list, "cart": cart}
    )
    response["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


def aisle(request, aisle_id):
    aisle = get_object_or_404(Aisle, id__exact=aisle_id)
    aisle_items = Item.objects.filter(aisle__exact=aisle_id, active=True)
    cart = get_session_cart(request.session)
    response = render(
        request,
        "aisle.html",
        {"aisle": aisle, "aisle_items": aisle_items, "cart": cart},
    )
    response["Cache-Control"] = "no-cache, no-store, must-revalidate"
    return response


@staff_member_required
def reset_items(request):
    """Reset the new and increase/no-change/decrease flags on every item."""
    Item.objects.all().update(new_changed=False, price_change="no_change")
    return HttpResponseRedirect("/catalogue/admin/catalogue/item/")


def aisle_mock(request):
    return render(request, "aisle_mock.html")
