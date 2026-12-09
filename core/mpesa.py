"""Thin Safaricom Daraja client for M-Pesa Express (STK Push).

All credentials come from settings (which read environment variables). Nothing here is
hard-coded, and nothing works until the MPESA_* values are filled in.
"""

import base64
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests
from django.conf import settings

SANDBOX_URL = "https://sandbox.safaricom.co.ke"
PRODUCTION_URL = "https://api.safaricom.co.ke"
TIMEOUT = 20

_token = {"value": None, "expires": 0.0}


class MpesaError(Exception):
    """Daraja could not be reached or refused the request."""


REQUIRED = (
    "MPESA_CONSUMER_KEY", "MPESA_CONSUMER_SECRET", "MPESA_SHORTCODE",
    "MPESA_PASSKEY", "MPESA_CALLBACK_BASE_URL", "MPESA_CALLBACK_SECRET",
)


def missing_settings():
    """Names (never values) of the required settings that are still blank."""
    return [k for k in REQUIRED if not getattr(settings, k, "")]


def is_configured():
    return not missing_settings()


def base_url():
    override = getattr(settings, "MPESA_BASE_URL", "")
    if override:
        return override.rstrip("/")
    return PRODUCTION_URL if settings.MPESA_ENV == "production" else SANDBOX_URL


def normalize_phone(raw):
    """07XX / 01XX / 7XX / 254… / +254… -> 2547XXXXXXXX or 2541XXXXXXXX, else None."""
    digits = re.sub(r"[\s\-()]", "", str(raw or ""))
    if digits.startswith("+"):
        digits = digits[1:]
    if digits.startswith("0"):
        digits = "254" + digits[1:]
    elif digits[:1] in ("7", "1") and len(digits) == 9:
        digits = "254" + digits
    if re.fullmatch(r"254[17]\d{8}", digits):
        return digits
    return None


def get_token():
    if _token["value"] and time.time() < _token["expires"]:
        return _token["value"]
    try:
        r = requests.get(
            f"{base_url()}/oauth/v1/generate",
            params={"grant_type": "client_credentials"},
            auth=(settings.MPESA_CONSUMER_KEY, settings.MPESA_CONSUMER_SECRET),
            timeout=TIMEOUT,
        )
        r.raise_for_status()
        data = r.json()
        _token["value"] = data["access_token"]
        _token["expires"] = time.time() + max(60, int(data.get("expires_in", 3599)) - 120)
    except (requests.RequestException, ValueError, KeyError) as exc:
        raise MpesaError("Could not get an M-Pesa access token.") from exc
    return _token["value"]


def _timestamp():
    return datetime.now(ZoneInfo("Africa/Nairobi")).strftime("%Y%m%d%H%M%S")


def _password(timestamp):
    raw = f"{settings.MPESA_SHORTCODE}{settings.MPESA_PASSKEY}{timestamp}"
    return base64.b64encode(raw.encode()).decode()


def _post(path, body):
    try:
        r = requests.post(
            f"{base_url()}{path}", json=body, timeout=TIMEOUT,
            headers={"Authorization": f"Bearer {get_token()}"},
        )
        data = r.json()
    except (requests.RequestException, ValueError) as exc:
        raise MpesaError("Could not reach M-Pesa.") from exc
    return r.status_code, data


def callback_url():
    base = settings.MPESA_CALLBACK_BASE_URL.rstrip("/")
    return f"{base}/api/mpesa/callback/{settings.MPESA_CALLBACK_SECRET}"


def stk_push(phone, amount, reference, description="Tukule Sai"):
    """Ask Daraja to put the payment prompt on the customer's phone. Returns the ids to track it."""
    ts = _timestamp()
    shortcode = settings.MPESA_SHORTCODE
    body = {
        "BusinessShortCode": shortcode,
        "Password": _password(ts),
        "Timestamp": ts,
        "TransactionType": settings.MPESA_TRANSACTION_TYPE,
        "Amount": int(amount),
        "PartyA": phone,
        "PartyB": settings.MPESA_PARTY_B or shortcode,
        "PhoneNumber": phone,
        "CallBackURL": callback_url(),
        "AccountReference": reference[:12],
        "TransactionDesc": description[:13],
    }
    status, data = _post("/mpesa/stkpush/v1/processrequest", body)
    if status != 200 or str(data.get("ResponseCode")) != "0" or not data.get("CheckoutRequestID"):
        raise MpesaError(data.get("errorMessage") or data.get("ResponseDescription") or "M-Pesa refused the request.")
    return {
        "checkout_request_id": data["CheckoutRequestID"],
        "merchant_request_id": data.get("MerchantRequestID", ""),
    }


def stk_query(checkout_request_id):
    """Ask Daraja what happened. Returns (state, result_code, description); state is
    pending | success | cancelled | failed."""
    ts = _timestamp()
    body = {
        "BusinessShortCode": settings.MPESA_SHORTCODE,
        "Password": _password(ts),
        "Timestamp": ts,
        "CheckoutRequestID": checkout_request_id,
    }
    status, data = _post("/mpesa/stkpushquery/v1/query", body)
    if "ResultCode" not in data:
        # Daraja answers "still processing" with an error body (500.001.1001), so treat it as pending.
        return "pending", None, data.get("errorMessage", "")
    code = int(data["ResultCode"])
    desc = data.get("ResultDesc", "")
    if code == 0:
        return "success", code, desc
    if code == 1032:
        return "cancelled", code, desc
    return "failed", code, desc
