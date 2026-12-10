from django.core.cache import cache
from django.test import TestCase, override_settings

from .models import DiningTable, Restaurant


@override_settings(STAFF_PIN="482915", ALLOWED_HOSTS=["testserver"])
class StaffSecurityTests(TestCase):
    def setUp(self):
        cache.clear()
        r = Restaurant.objects.create(slug="Demo", name="Demo")
        DiningTable.objects.create(restaurant=r, number=1)
        self.url = "/api/staff/Demo/floor"

    def get(self, pin=None, ip="10.0.0.9"):
        headers = {"HTTP_X_STAFF_PIN": pin} if pin else {}
        return self.client.get(self.url, HTTP_X_FORWARDED_FOR=ip, **headers)

    def test_no_pin_or_wrong_pin_is_refused_on_every_staff_route(self):
        for path in ("floor", "tables/1", "kitchen", "qr-links"):
            r = self.client.get(f"/api/staff/Demo/{path}")
            self.assertIn(r.status_code, (401, 404), path)
            self.assertNotEqual(r.status_code, 200, path)
        self.assertEqual(self.get().status_code, 401)
        self.assertEqual(self.get("0000").status_code, 401)

    def test_right_pin_works(self):
        self.assertEqual(self.get("482915").status_code, 200)

    def test_guessing_is_locked_out_even_for_the_right_pin(self):
        for n in range(10):
            self.assertEqual(self.get(f"{n:06d}").status_code, 401)
        locked = self.get("482915")
        self.assertEqual(locked.status_code, 429)
        self.assertIn("Too many", locked.json()["detail"])

    def test_lockout_is_per_address(self):
        for n in range(10):
            self.get(f"{n:06d}", ip="1.1.1.1")
        self.assertEqual(self.get("482915", ip="2.2.2.2").status_code, 200)

    def test_faking_the_first_forwarded_address_does_not_dodge_the_lockout(self):
        for n in range(10):
            self.get(f"{n:06d}", ip=f"6.6.6.{n}, 1.1.1.1")
        self.assertEqual(self.get("482915", ip="9.9.9.9, 1.1.1.1").status_code, 429)

    @override_settings(STAFF_PIN="")
    def test_with_no_pin_configured_staff_is_locked_not_open(self):
        self.assertEqual(self.get("").status_code, 401)
        self.assertEqual(self.get("anything").status_code, 401)

    def test_guest_endpoints_never_reveal_staff_data(self):
        menu = self.client.get("/api/r/Demo/menu").json()
        self.assertEqual(set(menu), {"restaurant", "items"})
        self.assertEqual(self.client.get("/api/session/not-a-real-token").status_code, 404)
        self.assertEqual(
            self.client.post("/api/r/Demo/tables/1/join", {"key": "wrong"}, content_type="application/json").status_code, 403)


@override_settings(STAFF_PIN="482915", ALLOWED_HOSTS=["testserver"])
class SpamLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.r = Restaurant.objects.create(slug="Demo", name="Demo")
        self.table = DiningTable.objects.create(restaurant=self.r, number=1)
        from .models import MenuItem
        self.item = MenuItem.objects.create(restaurant=self.r, category="Mains", name="Pilau", price=450)

    def join(self):
        r = self.client.post("/api/r/Demo/tables/1/join", {"key": self.table.qr_key}, content_type="application/json")
        self.assertEqual(r.status_code, 200)
        return r.json()["token"]

    def test_order_flood_is_stopped_then_other_tables_are_unaffected(self):
        token = self.join()
        body = {"nickname": "Amina", "items": [{"menu_item_id": self.item.id, "qty": 1}]}
        codes = [self.client.post(f"/api/session/{token}/orders", body, content_type="application/json").status_code
                 for _ in range(25)]
        self.assertEqual(codes.count(201), 20, codes)
        self.assertEqual(codes[-1], 429)
        other = DiningTable.objects.create(restaurant=self.r, number=2)
        t2 = self.client.post("/api/r/Demo/tables/2/join", {"key": other.qr_key}, content_type="application/json").json()["token"]
        ok = self.client.post(f"/api/session/{t2}/orders", body, content_type="application/json")
        self.assertEqual(ok.status_code, 201)

    def test_waiter_call_spam_is_stopped_with_a_friendly_message(self):
        token = self.join()
        last = None
        for _ in range(8):
            last = self.client.post(f"/api/session/{token}/call", {"reason": "water"}, content_type="application/json")
        self.assertEqual(last.status_code, 429)
        self.assertIn("wait", last.json()["detail"].lower())
        self.assertIn("Retry-After", last)

    def test_assistant_flood_is_stopped(self):
        codes = [self.client.post("/api/r/Demo/assistant", {"message": "lunch 500"}, content_type="application/json").status_code
                 for _ in range(65)]
        self.assertEqual(codes[-1], 429)
        self.assertEqual(codes.count(200), 60)
