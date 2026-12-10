"""Simple rate limits so nobody can flood the restaurant with orders, calls or messages.

Guests in one restaurant share a Wi-Fi address, so the limits that count by address are generous;
the tighter ones count per table session instead. Counters live in the server's memory cache, so
they reset when the server restarts and each gunicorn worker counts separately (the real limit
can be up to twice what is written here). That is plenty to stop spam and runaway scripts."""

from functools import wraps

from django.core.cache import cache
from rest_framework.response import Response


def client_id(request):
    """The caller's address. Behind Render's proxy the last X-Forwarded-For entry is the one the
    proxy added itself, so (unlike the first) a guest cannot fake it."""
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[-1].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def hit(bucket, limit, seconds):
    """Counts one use of `bucket`. Returns True if the caller is still within `limit` per `seconds`."""
    cache.add(bucket, 0, seconds)
    try:
        used = cache.incr(bucket)
    except ValueError:  # the counter expired between add and incr
        cache.set(bucket, 1, seconds)
        used = 1
    return used <= limit


def throttle(scope, limit, seconds, by="ip", message="You're doing that too fast. Please wait a moment and try again."):
    """Put under @api_view. `by` is "ip" or "token" (the session token in the URL)."""

    def decorator(fn):
        @wraps(fn)
        def wrapped(request, *args, **kwargs):
            who = client_id(request) if by == "ip" else str(kwargs.get("token", ""))
            if not hit(f"rl:{scope}:{who}", limit, seconds):
                response = Response({"detail": message}, status=429)
                response["Retry-After"] = str(seconds)
                return response
            return fn(request, *args, **kwargs)

        return wrapped

    return decorator
