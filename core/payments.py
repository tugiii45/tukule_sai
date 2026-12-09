"""Turns M-Pesa results into table state. Safe to call twice with the same result."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from . import mpesa
from .models import Payment, TableSession

PENDING_EXPIRES_AFTER = timedelta(seconds=120)
RECONCILE_AFTER = timedelta(seconds=10)

FRIENDLY = {
    1: "Your M-Pesa balance is too low. Top up and try again.",
    1032: "You cancelled the payment. You can try again.",
    1037: "The prompt timed out. Check your phone is on and try again.",
    2001: "Wrong M-Pesa PIN. Please try again.",
}


def friendly_message(p):
    if p.status == Payment.Status.SUCCEEDED:
        return "Paid. Thank you!"
    if p.status == Payment.Status.PENDING:
        return "Check your phone and enter your M-Pesa PIN."
    if p.status == Payment.Status.REVIEW:
        return "We received your payment but need a waiter to confirm it. Please call one."
    if p.status == Payment.Status.CANCELLED:
        return FRIENDLY[1032]
    return FRIENDLY.get(p.result_code, "The payment did not go through. You can try again.")


def serialize_payment(p):
    if p is None:
        return None
    return {
        "id": p.id, "status": p.status, "amount": p.amount, "phone_last3": p.phone[-3:],
        "receipt": p.mpesa_receipt or None, "message": friendly_message(p), "created_at": p.created_at,
    }


def latest_payment(session):
    items = list(session.payments.all())
    return items[-1] if items else None


def apply_result(checkout_request_id, code, desc="", receipt="", paid_amount=None):
    """Record Daraja's verdict. Returns the Payment, or None if we never created it."""
    from .views import session_total

    with transaction.atomic():
        p = (
            Payment.objects.select_for_update()
            .filter(checkout_request_id=checkout_request_id)
            .select_related("session")
            .first()
        )
        if p is None:
            return None
        if p.status in (Payment.Status.SUCCEEDED, Payment.Status.REVIEW):
            return p  # duplicate callback: nothing to do
        now = timezone.now()
        p.result_code, p.result_desc, p.completed_at = code, str(desc)[:300], now
        if code == 0:
            p.mpesa_receipt = receipt
            session = TableSession.objects.select_for_update().get(pk=p.session_id)
            total = session_total(
                TableSession.objects.prefetch_related("orders__items").get(pk=session.pk)
            )
            shortfall = paid_amount is not None and int(paid_amount) < total
            if session.closed_at or shortfall:
                p.status = Payment.Status.REVIEW
                p.note = (
                    "Paid after the table was closed." if session.closed_at
                    else f"Paid KES {paid_amount} but the bill is KES {total}."
                )
            else:
                p.status = Payment.Status.SUCCEEDED
                session.closed_at, session.payment_method = now, TableSession.Payment.MPESA
                session.save(update_fields=["closed_at", "payment_method"])
                session.calls.filter(resolved_at__isnull=True).update(resolved_at=now)
        elif code == 1032:
            p.status = Payment.Status.CANCELLED
        else:
            p.status = Payment.Status.FAILED
        p.save()
        return p


def expire_stale(session):
    cutoff = timezone.now() - PENDING_EXPIRES_AFTER
    session.payments.filter(status=Payment.Status.PENDING, created_at__lt=cutoff).update(
        status=Payment.Status.FAILED, result_code=1037, result_desc="No answer from the customer.",
        completed_at=timezone.now(),
    )


def reconcile_pending(session):
    """If the callback is late, ask Daraja directly. Callback stays the main path."""
    p = session.payments.filter(status=Payment.Status.PENDING).first()
    if p is None or not p.checkout_request_id:
        return
    if timezone.now() - p.created_at < RECONCILE_AFTER:
        return
    try:
        state, code, desc = mpesa.stk_query(p.checkout_request_id)
    except mpesa.MpesaError:
        return
    if state == "success":
        # A query result carries no receipt or amount; accept it only for the amount we asked for.
        apply_result(p.checkout_request_id, 0, desc, receipt="", paid_amount=p.amount)
    elif state in ("cancelled", "failed"):
        apply_result(p.checkout_request_id, code, desc)
