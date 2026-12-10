"""M-Pesa payment endpoints: start a prompt, check it, and receive Safaricom's callback."""

import hmac
import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from rest_framework.decorators import api_view
from rest_framework.response import Response

from . import mpesa, payments
from .models import Payment
from .throttle import throttle
from .views import error, load_session, serialize_session, session_total

log = logging.getLogger(__name__)
ACCEPTED = {"ResultCode": 0, "ResultDesc": "Accepted"}


@api_view(["POST"])
@throttle("pay", 6, 300, by="token", message="Too many payment attempts. Please wait a few minutes.")
def pay_mpesa(request, token):
    """Send the STK Push prompt. The guest sends only a phone number; the amount is always the server's bill."""
    session = load_session(token)
    if not mpesa.is_configured():
        return error("M-Pesa payments are not switched on yet. Please pay your waiter.", 503)
    if session.closed_at:
        return error("This table's bill is already closed.", 409)
    phone = mpesa.normalize_phone(request.data.get("phone"))
    if not phone:
        return error("Enter a Safaricom number like 0712 345 678.", 422)

    payments.expire_stale(session)
    amount = session_total(session)
    if amount <= 0:
        return error("There is nothing to pay for yet.", 409)

    try:
        with transaction.atomic():
            payment = Payment.objects.create(session=session, phone=phone, amount=amount)
    except IntegrityError:
        return error("A payment is already in progress for this table.", 409)

    try:
        ids = mpesa.stk_push(phone, amount, f"Table{session.table.number}")
    except mpesa.MpesaError as exc:
        log.warning("STK push failed for session %s: %s", session.pk, exc)
        payment.status, payment.note = Payment.Status.FAILED, str(exc)[:300]
        payment.save(update_fields=["status", "note"])
        return error("We could not send the M-Pesa prompt. Please try again or pay your waiter.", 502)

    payment.checkout_request_id = ids["checkout_request_id"]
    payment.merchant_request_id = ids["merchant_request_id"]
    payment.save(update_fields=["checkout_request_id", "merchant_request_id"])
    return Response(serialize_session(load_session(token)), status=201)


@api_view(["POST"])
@throttle("paycheck", 120, 60, by="token")
def check_payment(request, token):
    """The phone polls this; if Safaricom's callback is late we ask Daraja ourselves."""
    session = load_session(token)
    payments.expire_stale(session)
    payments.reconcile_pending(session)
    return Response(serialize_session(load_session(token)))


@api_view(["POST"])
def mpesa_callback(request, secret):
    """Safaricom posts the result here. The secret in the URL is our only proof it is really them."""
    expected = settings.MPESA_CALLBACK_SECRET
    if not expected or not hmac.compare_digest(secret.encode(), expected.encode()):
        return error("Not found.", 404)
    try:
        cb = request.data["Body"]["stkCallback"]
        checkout_id = str(cb["CheckoutRequestID"])
        code = int(cb["ResultCode"])
    except (KeyError, TypeError, ValueError):
        return Response(ACCEPTED)  # nothing useful to act on; never make Safaricom retry

    meta = {}
    items = (cb.get("CallbackMetadata") or {}).get("Item") or []
    for it in items:
        if isinstance(it, dict) and "Name" in it:
            meta[it["Name"]] = it.get("Value")
    try:
        paid = int(float(meta["Amount"])) if "Amount" in meta else None
    except (TypeError, ValueError):
        paid = None
    try:
        payments.apply_result(
            checkout_id, code, cb.get("ResultDesc", ""), str(meta.get("MpesaReceiptNumber", "")), paid
        )
    except Exception:  # noqa: BLE001 - we still answer 200; reconciliation will catch up
        log.exception("Could not apply M-Pesa callback %s", checkout_id)
    return Response(ACCEPTED)
