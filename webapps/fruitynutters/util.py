from fruitynutters.cart.models import Cart


def get_session_cart(session):
    """Return the Cart referenced by this session, creating one if needed."""
    cart_id = session.get("cart_id")
    if cart_id:
        try:
            return Cart.objects.get(id__exact=cart_id)
        except Cart.DoesNotExist:
            del session["cart_id"]
    cart = Cart()
    cart.save()
    session["cart_id"] = cart.id
    return cart


# Ported from Recipe 3.9 in Secure Programming Cookbook for C and C++ by
# John Viega and Matt Messier (O'Reilly 2003).
_RFC822_SPECIALS = '()<>@,;:\\"[]'


def isAddressValid(addr):
    """Return True if `addr` looks like a plausible RFC822 email address."""
    # Validate the name portion (name@domain).
    c = 0
    while c < len(addr):
        if addr[c] == '"' and (not c or addr[c - 1] == "." or addr[c - 1] == '"'):
            c += 1
            while c < len(addr):
                if addr[c] == '"':
                    break
                if addr[c] == "\\" and addr[c + 1] == " ":
                    c += 2
                    continue
                if ord(addr[c]) < 32 or ord(addr[c]) >= 127:
                    return False
                c += 1
            else:
                return False
            if addr[c] == "@":
                break
            if addr[c] != ".":
                return False
            c += 1
            continue
        if addr[c] == "@":
            break
        if ord(addr[c]) <= 32 or ord(addr[c]) >= 127:
            return False
        if addr[c] in _RFC822_SPECIALS:
            return False
        c += 1
    if not c or addr[c - 1] == ".":
        return False

    # Validate the domain portion.
    domain = c = c + 1
    if domain >= len(addr):
        return False
    count = 0
    while c < len(addr):
        if addr[c] == ".":
            if c == domain or addr[c - 1] == ".":
                return False
            count += 1
        if ord(addr[c]) <= 32 or ord(addr[c]) >= 127:
            return False
        if addr[c] in _RFC822_SPECIALS:
            return False
        c += 1

    return count >= 1
