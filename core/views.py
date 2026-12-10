import hmac

from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import DiningTable, MenuItem, Order, OrderItem, Restaurant, TableSession, WaiterCall

CALL_REASONS = {"assistance", "water", "problem", "other"}

from .throttle import throttle


def error(message, status):
    return Response({"detail": message}, status=status)


def load_session(token):
    return get_object_or_404(
        TableSession.objects.select_related("table", "restaurant").prefetch_related("orders__items", "calls", "payments"),
        token=token,
    )


def light_session(token):
    """The session without its orders: one query, for actions that only need to check its state."""
    return get_object_or_404(TableSession.objects.select_related("table", "restaurant"), token=token)


def bill_total(session):
    """The bill as one database sum, instead of loading every order and item."""
    return (
        OrderItem.objects.filter(order__session=session)
        .exclude(status=OrderItem.Status.CANCELLED)
        .aggregate(total=Sum(F("price") * F("qty")))["total"]
        or 0
    )


def session_total(session):
    return sum(
        i.price * i.qty
        for o in session.orders.all()
        for i in o.items.all()
        if i.status != OrderItem.Status.CANCELLED
    )


def serialize_session(s):
    from . import mpesa
    from .payments import latest_payment, serialize_payment

    return {
        "session_id": s.id,
        "restaurant_name": s.restaurant.name,
        "table_number": s.table.number,
        "opened_at": s.opened_at,
        "closed_at": s.closed_at,
        "bill_requested_at": s.bill_requested_at,
        "payment_method": s.payment_method or None,
        "total": session_total(s),
        "orders": [
            {
                "id": o.id,
                "nickname": o.nickname,
                "created_at": o.created_at,
                "items": [
                    {
                        "id": i.id, "name": i.name, "price": i.price, "qty": i.qty,
                        "note": i.note or None, "station": i.station, "status": i.status,
                    }
                    for i in o.items.all()
                ],
            }
            for o in s.orders.all()
        ],
        "calls": [
            {"id": c.id, "reason": c.reason, "created_at": c.created_at}
            for c in s.calls.all()
            if c.resolved_at is None
        ],
        "mpesa_enabled": mpesa.is_configured(),
        "payment": serialize_payment(latest_payment(s)),
        "wifi": {"name": s.restaurant.wifi_name, "password": s.restaurant.wifi_password},
    }


@api_view(["POST"])
@throttle("assistant", 60, 60)
def assistant(request, slug):
    """The 'Help me choose' chat. Needs no session: the menu is public."""
    from .assistant import reply_for

    restaurant = get_object_or_404(Restaurant, slug=slug)
    message = str(request.data.get("message", "")).strip()[:300]
    if not message:
        return error("Say what you feel like eating.", 422)
    context = request.data.get("context")
    context = context if isinstance(context, dict) else {}
    safe = {}
    for key in ("budget", "people", "page"):
        value = context.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 100000:
            safe[key] = value
    if context.get("meal") in MenuItem.MEAL_TIMES:
        safe["meal"] = context["meal"]
    if isinstance(context.get("per_person"), bool):
        safe["per_person"] = context["per_person"]
    items = list(MenuItem.objects.filter(restaurant=restaurant, available=True))
    return Response(reply_for(items, message, safe))


@api_view(["GET"])
def health(request):
    from . import mpesa

    # Only the names of settings that are still blank are shown, never their values.
    return Response({"ok": True, "mpesa": mpesa.is_configured(), "mpesa_missing": mpesa.missing_settings()})


@api_view(["GET"])
def menu(request, slug):
    r = get_object_or_404(Restaurant, slug=slug)
    return Response({
        "restaurant": {"name": r.name, "slug": r.slug},
        "items": [
            {
                "id": i.id, "category": i.category, "name": i.name, "description": i.description,
                "price": i.price, "photo_url": i.photo_url or None, "emoji": i.emoji,
                "station": i.station, "available": i.available,
            }
            for i in r.menu_items.order_by("id")
        ],
    })


@api_view(["POST"])
@throttle("join", 120, 600)
def join_table(request, slug, number):
    """Scanning the QR code lands here. First scan opens the table's session; later scans join it."""
    r = get_object_or_404(Restaurant, slug=slug)
    table = get_object_or_404(DiningTable, restaurant=r, number=number)
    key = str(request.data.get("key", ""))
    if not hmac.compare_digest(table.qr_key.encode(), key.encode()):
        return error("This QR code is not valid. Please ask your waiter.", 403)

    session = TableSession.objects.filter(table=table, closed_at__isnull=True).first()
    if session is None:
        try:
            with transaction.atomic():
                session = TableSession.objects.create(restaurant=r, table=table)
        except IntegrityError:
            # Two phones scanned at the same moment; the other one won. Join theirs.
            session = TableSession.objects.get(table=table, closed_at__isnull=True)
    return Response({"token": session.token, "table_number": table.number, "restaurant_name": r.name})


@api_view(["GET"])
def session_state(request, token):
    return Response(serialize_session(load_session(token)))


@api_view(["POST"])
@throttle("order", 20, 60, by="token", message="Too many orders at once. Please wait a minute.")
def place_order(request, token):
    session = light_session(token)
    if session.closed_at:
        return error("This table's bill is already closed.", 409)
    if session.payments.filter(status="pending").exists():
        return error("A payment is in progress. Please wait until it finishes.", 409)

    nickname = str(request.data.get("nickname", "")).strip()[:30]
    lines = request.data.get("items")
    if not nickname:
        return error("Please enter your name for the table.", 422)
    if not isinstance(lines, list) or not 1 <= len(lines) <= 30:
        return error("Your order is empty.", 422)

    parsed = []
    for line in lines:
        try:
            item_id, qty = int(line["menu_item_id"]), int(line["qty"])
        except (KeyError, TypeError, ValueError):
            return error("Invalid order.", 422)
        if not 1 <= qty <= 20:
            return error("Quantity must be between 1 and 20.", 422)
        parsed.append((item_id, qty, str(line.get("note") or "").strip()[:200]))

    found = MenuItem.objects.in_bulk([p[0] for p in parsed])
    menu_items = {pk: mi for pk, mi in found.items() if mi.restaurant_id == session.restaurant_id}
    if any(p[0] not in menu_items for p in parsed):
        return error("Some items are not on this menu.", 422)
    sold_out = sorted(mi.name for mi in menu_items.values() if not mi.available)
    if sold_out:
        return error("Sorry, sold out: " + ", ".join(sold_out), 409)

    with transaction.atomic():
        order = Order.objects.create(session=session, nickname=nickname)
        OrderItem.objects.bulk_create([
            OrderItem(
                order=order, menu_item=menu_items[item_id], name=menu_items[item_id].name,
                price=menu_items[item_id].price, station=menu_items[item_id].station, qty=qty, note=note,
            )
            for item_id, qty, note in parsed
        ])
        if session.bill_requested_at:  # ordering more means they're not ready for the bill yet
            session.bill_requested_at = None
            session.save(update_fields=["bill_requested_at"])
    return Response(serialize_session(load_session(token)), status=201)


def open_call(session, reason):
    """One open call per reason, so repeated taps don't flood the waiters."""
    if not session.calls.filter(reason=reason, resolved_at__isnull=True).exists():
        WaiterCall.objects.create(session=session, reason=reason)


@api_view(["POST"])
@throttle("call", 6, 60, by="token", message="The waiter has been called already. Please wait a moment.")
def call_waiter(request, token):
    session = light_session(token)
    if session.closed_at:
        return error("This table's bill is already closed.", 409)
    reason = request.data.get("reason", "assistance")
    if reason not in CALL_REASONS:
        return error("Unknown reason.", 422)
    open_call(session, reason)
    return Response(serialize_session(load_session(token)))


@api_view(["POST"])
@throttle("bill", 6, 60, by="token", message="The bill was already requested. Please wait a moment.")
def request_bill(request, token):
    session = light_session(token)
    if session.closed_at:
        return error("This table's bill is already closed.", 409)
    if bill_total(session) == 0:
        return error("There is nothing to pay for yet.", 409)
    if not session.bill_requested_at:
        session.bill_requested_at = timezone.now()
        session.save(update_fields=["bill_requested_at"])
    open_call(session, "bill")
    return Response(serialize_session(load_session(token)))