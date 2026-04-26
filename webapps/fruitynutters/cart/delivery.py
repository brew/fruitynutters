"""Pluggable order-delivery backends.

Production emails the order PDF to the food coop. Local development can swap
in a filesystem backend that writes the PDF to a directory on disk instead.
Selection is via the ``ORDER_DELIVERY_BACKEND`` setting (``"email"`` or
``"filesystem"``).
"""

from abc import ABC, abstractmethod
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.core.mail import EmailMessage


class OrderDelivery(ABC):
    @abstractmethod
    def deliver(
        self,
        pdf_bytes: bytes,
        filename: str,
        member_name: str,
        member_email: str,
        order_comments: str,
    ) -> None:
        """Deliver the order PDF. Implementations may raise their native I/O
        exceptions (e.g. ``SMTPException``, ``OSError``); the view catches
        them at the call site."""


class EmailOrderDelivery(OrderDelivery):
    def deliver(self, pdf_bytes, filename, member_name, member_email, order_comments):
        body = "Order attached. \n\n"
        if order_comments:
            body += "The order has the following comments:\n"
            body += "#####################\n\n"
            body += order_comments
            body += "\n\n"

        message = EmailMessage(
            f"[FruityNuttersOrder] {member_name}",
            body,
            settings.ORDER_FORM_SEND_EMAIL,
            [settings.ORDER_FORM_REPLY_TO_EMAIL, member_email],
            headers={"Reply-To": settings.ORDER_FORM_REPLY_TO_EMAIL},
        )
        message.attach(filename, pdf_bytes, "application/pdf")
        message.send()


class FileSystemOrderDelivery(OrderDelivery):
    def deliver(self, pdf_bytes, filename, member_name, member_email, order_comments):
        output_dir = settings.ORDER_DELIVERY_OUTPUT_DIR
        if not output_dir:
            raise ImproperlyConfigured(
                "ORDER_DELIVERY_OUTPUT_DIR must be set when using the filesystem delivery backend",
            )
        Path(output_dir, filename).write_bytes(pdf_bytes)


def get_order_delivery() -> OrderDelivery:
    backend = settings.ORDER_DELIVERY_BACKEND
    if backend == "email":
        return EmailOrderDelivery()
    if backend == "filesystem":
        return FileSystemOrderDelivery()
    raise ImproperlyConfigured(
        f"Unknown ORDER_DELIVERY_BACKEND {backend!r}; expected 'email' or 'filesystem'",
    )
