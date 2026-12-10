from django.core.cache import cache
from datetime import timedelta
from unittest import mock

from django.test import TestCase, override_settings
from django.utils import timezone

from . import mpesa
from .models import DiningTable, MenuItem, Payment, Restaurant, TableSession

CONFIG = dict(
    STAFF_PIN="1234", ALLOWED_HOSTS=["testserver"],
    MPESA_ENV="sandbox", MPESA_BASE_URL="", MPESA_CONSUMER_KEY="k", MPESA_CONSUMER_SECRET="s",
    MPESA_SHORTCODE="174379", MPESA_PASSKEY="pk", MPESA_TRANSACTION_TYPE="CustomerPayBillOnline",
    MPESA_PARTY_B="", MPESA_CALLBACK_BASE_URL="https://api.example.com", MPESA_CALLBACK_SECRET="sekret",
)
CB = "/api/mpesa/callback/sekret"


def callback(checkout, code=0, amount=1150, receipt="QWE123"):
    body = {"MerchantRequestID": "m1", "CheckoutRequestID": checkout, "ResultCode": code,
            "ResultDesc": "done"}
    if code == 0:
        body["CallbackMetadata"] = {"Item": [
            {"Name": "Amount", "Value": amount}, {"Name": "MpesaReceiptNumber", "Value": receipt},
            {"Name": "PhoneNumber", "Value": 254712345678},
        ]}
    return {"Body": {"stkCallback": body}}


@override_settings(**CONFIG)
class MpesaFlowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.r = Restaurant.objects.create(slug="Demo", name="Demo")
        self.table = DiningTable.objects.create(restaurant=self.r, number=1)
        self.item = MenuItem.objects.create(restaurant=self.r, category="M", name="Pilau", price=450)
        self.item2 = MenuItem.objects.create(restaurant=self.r, category="M", name="Nyama", price=700)
        res = self.post("/api/r/Demo/tables/1/join", {"key": self.table.qr_key})
        self.token = res.json()["token"]
        self.post(f"/api/session/{self.token}/orders", {"nickname": "Amina", "items": [
            {"menu_item_id": self.item.id, "qty": 1}, {"menu_item_id": self.item2.id, "qty": 1}]})
        self.n = 0

    def post(self, url, data=None, staff=False):
        return self.client.post(url, data or {}, content_type="application/json",
                                headers={"X-Staff-Pin": "1234"} if staff else {})

    def push(self, **kw):
        self.n += 1
        return mock.patch("core.mpesa.stk_push", return_value={
            "checkout_request_id": f"ws_CO_{self.n}", "merchant_request_id": "m1"}, **kw)

    def pay(self, phone="0712 345 678"):
        return self.post(f"/api/session/{self.token}/pay/mpesa", {"phone": phone})

    def state(self):
        return self.client.get(f"/api/session/{self.token}").json()

    # ---- starting ----
    @override_settings(MPESA_PASSKEY="")
    def test_not_configured(self):
        self.assertFalse(self.state()["mpesa_enabled"])
        self.assertEqual(self.pay().status_code, 503)

    def test_bad_phone(self):
        self.assertEqual(self.pay("12345").status_code, 422)

    def test_success_flow(self):
        with self.push() as m:
            res = self.pay()
        self.assertEqual(res.status_code, 201)
        m.assert_called_once_with("254712345678", 1150, "Table1")
        self.assertEqual(res.json()["payment"]["status"], "pending")
        self.assertEqual(self.pay().status_code, 409)  # duplicate while pending
        order = self.post(f"/api/session/{self.token}/orders", {"nickname": "B", "items": [
            {"menu_item_id": self.item.id, "qty": 1}]})
        self.assertEqual(order.status_code, 409)  # bill locked while paying
        floor = self.client.get("/api/staff/Demo/floor", headers={"X-Staff-Pin": "1234"}).json()
        self.assertEqual(floor["tables"][0]["state"], "paying")

        self.assertEqual(self.post(CB, callback("ws_CO_1")).status_code, 200)
        s = self.state()
        self.assertIsNotNone(s["closed_at"])
        self.assertEqual(s["payment_method"], "mpesa")
        self.assertEqual(s["payment"]["receipt"], "QWE123")
        self.post(CB, callback("ws_CO_1", receipt="OTHER"))  # duplicate callback is a no-op
        self.assertEqual(Payment.objects.get().mpesa_receipt, "QWE123")

    def test_cancel_then_retry(self):
        with self.push():
            self.pay()
        self.post(CB, callback("ws_CO_1", code=1032))
        self.assertEqual(self.state()["payment"]["status"], "cancelled")
        self.assertIsNone(self.state()["closed_at"])
        with self.push():
            self.assertEqual(self.pay().status_code, 201)

    def test_wrong_secret(self):
        self.assertEqual(self.post("/api/mpesa/callback/nope", callback("x")).status_code, 404)

    @override_settings(MPESA_CALLBACK_SECRET="")
    def test_empty_secret_never_matches(self):
        self.assertEqual(self.post("/api/mpesa/callback/", callback("x")).status_code, 404)

    def test_garbage_callback_still_200(self):
        self.assertEqual(self.post(CB, {"hello": 1}).status_code, 200)
        self.assertEqual(self.post(CB, callback("unknown")).status_code, 200)

    def test_amount_shortfall_needs_review(self):
        with self.push():
            self.pay()
        self.post(CB, callback("ws_CO_1", amount=100))
        s = self.state()
        self.assertIsNone(s["closed_at"])
        self.assertEqual(s["payment"]["status"], "review")

    def test_push_failure(self):
        with mock.patch("core.mpesa.stk_push", side_effect=mpesa.MpesaError("boom")):
            self.assertEqual(self.pay().status_code, 502)
        self.assertEqual(Payment.objects.get().status, "failed")
        with self.push():
            self.assertEqual(self.pay().status_code, 201)

    def test_query_reconciliation(self):
        with self.push():
            self.pay()
        url = f"/api/session/{self.token}/pay/mpesa/check"
        with mock.patch("core.mpesa.stk_query") as q:
            self.post(url)
            q.assert_not_called()  # too soon
            Payment.objects.update(created_at=timezone.now() - timedelta(seconds=30))
            q.return_value = ("pending", None, "")
            self.assertEqual(self.post(url).json()["payment"]["status"], "pending")
            q.return_value = ("success", 0, "ok")
            self.assertIsNotNone(self.post(url).json()["closed_at"])

    def test_stale_expiry_then_late_success(self):
        with self.push():
            self.pay()
        Payment.objects.update(created_at=timezone.now() - timedelta(minutes=5))
        s = self.post(f"/api/session/{self.token}/pay/mpesa/check").json()
        self.assertEqual(s["payment"]["status"], "failed")
        self.post(CB, callback("ws_CO_1"))  # customer paid at the last second
        self.assertIsNotNone(self.state()["closed_at"])

    def test_late_success_after_staff_closed(self):
        with self.push():
            self.pay()
        sid = TableSession.objects.get().id
        self.post(f"/api/staff/Demo/sessions/{sid}/close", {"payment_method": "cash"}, staff=True)
        self.post(CB, callback("ws_CO_1"))
        self.assertEqual(Payment.objects.get().status, "review")
        self.assertEqual(TableSession.objects.get().payment_method, "cash")

    def test_phone_normalisation(self):
        n = mpesa.normalize_phone
        for raw in ("0712345678", "+254712345678", "254712345678", "712345678", "0712 345 678"):
            self.assertEqual(n(raw), "254712345678")
        self.assertEqual(n("0112345678"), "254112345678")
        for raw in ("", None, "0612345678", "07123456", "abc"):
            self.assertIsNone(n(raw))


@override_settings(**CONFIG)
class DarajaRequestTests(TestCase):
    def setUp(self):
        cache.clear()
        mpesa._token.update(value=None, expires=0.0)

    def test_stk_request_shape(self):
        token = mock.Mock(status_code=200); token.json.return_value = {"access_token": "tok", "expires_in": "3599"}
        push = mock.Mock(status_code=200)
        push.json.return_value = {"ResponseCode": "0", "CheckoutRequestID": "c1", "MerchantRequestID": "m1"}
        with mock.patch("core.mpesa.requests.get", return_value=token) as g, \
                mock.patch("core.mpesa.requests.post", return_value=push) as p:
            ids = mpesa.stk_push("254712345678", 1150, "Table1", "Tukule Sai order")
        self.assertEqual(ids["checkout_request_id"], "c1")
        self.assertEqual(g.call_args.kwargs["auth"], ("k", "s"))
        self.assertTrue(g.call_args.args[0].startswith("https://sandbox.safaricom.co.ke"))
        body = p.call_args.kwargs["json"]
        self.assertEqual(p.call_args.kwargs["headers"]["Authorization"], "Bearer tok")
        self.assertEqual(body["Amount"], 1150)
        self.assertEqual(body["TransactionType"], "CustomerPayBillOnline")
        self.assertEqual(body["PartyB"], "174379")
        self.assertEqual(body["CallBackURL"], "https://api.example.com/api/mpesa/callback/sekret")
        self.assertLessEqual(len(body["TransactionDesc"]), 13)
        import base64
        self.assertEqual(base64.b64decode(body["Password"]).decode(), "174379pk" + body["Timestamp"])
        self.assertEqual(len(body["Timestamp"]), 14)
