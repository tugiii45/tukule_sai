"""Staff-side API: floor view, accept orders, kitchen/bar screens, calls, closing a table.

Everything here needs the staff PIN in an `X-Staff-Pin` header, and every lookup is
scoped to the restaurant in the URL, so one restaurant can never touch another's data.
"""

import hmac
from functools import wraps

from django.conf import settings
from django.core.cache import cache
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import DiningTable, MenuItem, Order, OrderItem, Restaurant, TableSession, WaiterCall
from .views import error, session_total, serialize_session

# Which status an item may move to from its current one.
TRANSITIONS = {
    "placed": {"accepted", "cancelled"},
    "accepted": {"preparing", "cancelled"},
    "preparing": {"ready"},
    "ready": {"served"},
    "served": set(),
    "cancelled": set(),
}


def pin_ok(pin):
    return bool(pin) and hmac.compare_digest(pin.encode(), str(settings.STAFF_PIN).encode())


# Wrong-PIN throttle: after MAX_MISSES wrong PINs from one address, that address is locked out for
# LOCKOUT_SECONDS, even if it then tries the right one. This stops anyone guessing a PIN.
MAX_MISSES = 10
LOCKOUT_SECONDS = 600


def client_id(request):
    """The caller's address. Behind Render's proxy the last X-Forwarded-For entry is the one the
    proxy added itself, so (unlike the first) a guest cannot fake it."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def staff_api(methods):
    """An API view that returns 401 unless the request carries the staff PIN."""

    def decorator(fn):
        @wraps(fn)
        def guarded(request, *args, **kwargs):
            bucket = f"pinmiss:{client_id(request)}"
            if cache.get(bucket, 0) >= MAX_MISSES:
                return error("Too many wrong PINs. Wait 10 minutes and try again.", 429)
            if not pin_ok(request.headers.get("X-Staff-Pin")):
                cache.add(bucket, 0, LOCKOUT_SECONDS)
                try:
                    cache.incr(bucket)
                except ValueError:
                    cache.set(bucket, 1, LOCKOUT_SECONDS)
                return error("Staff PIN required.", 401)
            return fn(request, *args, **kwargs)

        return api_view(methods)(guarded)

    return decorator


def table_state(session):
    """The colour a table shows on the waiter's floor view, most urgent first."""
    if session is None:
        return "free"
    if any(p.status in ("pending", "review") for p in session.payments.all()):
        return "paying"
    open_calls = [c for c in session.calls.all() if c.resolved_at is None]
    if any(c.reason != "bill" for c in open_calls):
        return "help"
    if session.bill_requested_at:
        return "bill"
    items = [i for o in session.orders.all() for i in o.items.all() if i.status != "cancelled"]
    if any(i.status == "placed" for i in items):
        return "new_order"
    if any(i.status in ("accepted", "preparing") for i in items):
        return "cooking"
    if any(i.status == "ready" for i in items):
        return "ready"
    if items:
        return "served"
    return "seated"


def item_json(i):
    return {
        "id": i.id, "name": i.name, "price": i.price, "qty": i.qty, "note": i.note or None,
        "station": i.station, "status": i.status, "created_at": i.created_at, "updated_at": i.updated_at,
    }


@staff_api(["GET"])
def floor(request, slug):
    r = get_object_or_404(Restaurant, slug=slug)
    open_sessions = {
        s.table_id: s
        for s in TableSession.objects.filter(restaurant=r, closed_at__isnull=True)
        .select_related("table")
        .prefetch_related("orders__items", "calls", "payments")
    }
    tables = []
    for t in r.tables.order_by("number"):
        s = open_sessions.get(t.id)
        items = [i for o in s.orders.all() for i in o.items.all() if i.status != "cancelled"] if s else []
        tables.append({
            "number": t.number,
            "state": table_state(s),
            "session_id": s.id if s else None,
            "opened_at": s.opened_at if s else None,
            "guests": len({o.nickname.lower() for o in s.orders.all()}) if s else 0,
            "total": session_total(s) if s else 0,
            "pending": sum(1 for i in items if i.status == "placed"),
            "ready": sum(1 for i in items if i.status == "ready"),
            "calls": [
                {"id": c.id, "reason": c.reason, "created_at": c.created_at}
                for c in s.calls.all()
                if c.resolved_at is None
            ] if s else [],
        })
    return Response({"restaurant": r.name, "tables": tables})


@staff_api(["GET"])
def table_detail(request, slug, number):
    r = get_object_or_404(Restaurant, slug=slug)
    table = get_object_or_404(DiningTable, restaurant=r, number=number)
    session = (
        TableSession.objects.filter(table=table, closed_at__isnull=True)
        .select_related("table", "restaurant")
        .prefetch_related("orders__items", "calls", "payments")
        .first()
    )
    return Response({"table_number": table.number, "session": serialize_session(session) if session else None})


@staff_api(["POST"])
def accept_order(request, slug, order_id):
    """The one tap: every waiting item in the order moves on to the kitchen or bar."""
    r = get_object_or_404(Restaurant, slug=slug)
    order = get_object_or_404(Order, pk=order_id, session__restaurant=r)
    accepted = order.items.filter(status="placed").update(status="accepted", updated_at=timezone.now())
    return Response({"accepted": accepted})


@staff_api(["POST"])
def set_item_status(request, slug, item_id):
    r = get_object_or_404(Restaurant, slug=slug)
    item = get_object_or_404(OrderItem, pk=item_id, order__session__restaurant=r)
    new = request.data.get("status")
    if not isinstance(new, str) or new not in TRANSITIONS:
        return error("Unknown status.", 422)
    if new not in TRANSITIONS[item.status]:
        return error(f"Cannot move an item from '{item.status}' to '{new}'.", 409)
    item.status = new
    item.save(update_fields=["status", "updated_at"])
    return Response(item_json(item))


@staff_api(["GET"])
def station_items(request, slug):
    """Tickets for one station: accepted by staff and not yet served."""
    r = get_object_or_404(Restaurant, slug=slug)
    station = request.query_params.get("station", "kitchen")
    if station not in ("kitchen", "bar"):
        return error("Unknown station.", 422)
    rows = (
        OrderItem.objects.filter(
            order__session__restaurant=r,
            order__session__closed_at__isnull=True,
            station=station,
            status__in=["accepted", "preparing", "ready"],
        )
        .select_related("order__session__table")
        .order_by("created_at", "id")
    )
    return Response({
        "station": station,
        "items": [
            {**item_json(i), "order_id": i.order_id, "table_number": i.order.session.table.number}
            for i in rows
        ],
    })


@staff_api(["POST"])
def resolve_call(request, slug, call_id):
    r = get_object_or_404(Restaurant, slug=slug)
    call = get_object_or_404(WaiterCall, pk=call_id, session__restaurant=r)
    if call.resolved_at is None:
        call.resolved_at = timezone.now()
        call.save(update_fields=["resolved_at"])
    return Response({"resolved": True})


@staff_api(["POST"])
def close_session(request, slug, session_id):
    """Staff-confirmed payment for now (cash or card at the table). M-Pesa will close it from its callback."""
    r = get_object_or_404(Restaurant, slug=slug)
    session = get_object_or_404(
        TableSession.objects.prefetch_related("orders__items"), pk=session_id, restaurant=r
    )
    method = request.data.get("payment_method")
    if method not in TableSession.Payment.values:
        return error("Choose how the table paid.", 422)
    if session.closed_at:
        return error("Already closed.", 409)
    now = timezone.now()
    session.closed_at = now
    session.payment_method = method
    session.save(update_fields=["closed_at", "payment_method"])
    session.calls.filter(resolved_at__isnull=True).update(resolved_at=now)
    return Response({"closed": True, "total": session_total(session), "payment_method": method})


@staff_api(["POST"])
def set_availability(request, slug, item_id):
    r = get_object_or_404(Restaurant, slug=slug)
    item = get_object_or_404(MenuItem, pk=item_id, restaurant=r)
    value = request.data.get("available")
    if not isinstance(value, bool):
        return error("'available' must be true or false.", 422)
    item.available = value
    item.save(update_fields=["available"])
    return Response({"id": item.id, "available": item.available})


@staff_api(["GET"])
def qr_links(request, slug):
    r = get_object_or_404(Restaurant, slug=slug)
    base = settings.FRONTEND_URL.rstrip("/")
    return Response({
        "links": [
            {"table": t.number, "url": f"{base}/t/{r.slug}/{t.number}?k={t.qr_key}"}
            for t in r.tables.order_by("number")
        ]
    })
