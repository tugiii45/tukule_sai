from django.core.cache import cache
from django.test import TestCase, override_settings

from .models import DiningTable, MenuItem, Restaurant, TableSession

STAFF = {"X-Staff-Pin": "1234"}

MENU = [
    ("Mains", "Nyama Choma", 850, "kitchen"),
    ("Mains", "Pilau", 450, "kitchen"),
    ("Drinks", "Tusker Lager", 300, "bar"),
]


@override_settings(STAFF_PIN="1234", ALLOWED_HOSTS=["testserver"])
class TukuleFlowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.r = Restaurant.objects.create(slug="Demo", name="Demo", wifi_name="Guest", wifi_password="chakula")
        for n in range(1, 8):
            DiningTable.objects.create(restaurant=self.r, number=n)
        self.items = {
            name: MenuItem.objects.create(restaurant=self.r, category=cat, name=name, price=price, station=station)
            for cat, name, price, station in MENU
        }

    # ---------- helpers ----------

    def get(self, url, staff=False):
        return self.client.get(url, headers=STAFF if staff else {})

    def post(self, url, data=None, staff=False):
        return self.client.post(url, data or {}, content_type="application/json", headers=STAFF if staff else {})

    def join(self, number=5):
        key = DiningTable.objects.get(restaurant=self.r, number=number).qr_key
        res = self.post(f"/api/r/Demo/tables/{number}/join", {"key": key})
        self.assertEqual(res.status_code, 200, res.content)
        return res.json()["token"]

    def order(self, token, nickname, *lines):
        items = [{"menu_item_id": self.items[name].id, "qty": qty, **({"note": note} if note else {})}
                 for name, qty, note in lines]
        return self.post(f"/api/session/{token}/orders", {"nickname": nickname, "items": items})

    def floor_state(self, number):
        tables = self.get("/api/staff/Demo/floor", staff=True).json()["tables"]
        return next(t["state"] for t in tables if t["number"] == number)

    def kitchen(self, station):
        return self.get(f"/api/staff/Demo/kitchen?station={station}", staff=True).json()["items"]

    def set_status(self, item_id, status):
        return self.post(f"/api/staff/Demo/items/{item_id}/status", {"status": status}, staff=True)

    # ---------- joining ----------

    def test_wrong_qr_key_is_rejected(self):
        res = self.post("/api/r/Demo/tables/5/join", {"key": "guessed-it"})
        self.assertEqual(res.status_code, 403)

    def test_two_phones_share_one_session_per_table(self):
        self.assertEqual(self.join(5), self.join(5))
        self.assertNotEqual(self.join(5), self.join(6))

    def test_only_one_open_session_per_table(self):
        self.join(5)
        self.join(5)
        self.assertEqual(TableSession.objects.filter(table__number=5, closed_at__isnull=True).count(), 1)

    # ---------- staff access ----------

    def test_staff_routes_need_the_pin(self):
        self.assertEqual(self.get("/api/staff/Demo/floor").status_code, 401)
        res = self.client.get("/api/staff/Demo/floor", headers={"X-Staff-Pin": "0000"})
        self.assertEqual(res.status_code, 401)
        self.assertEqual(self.get("/api/staff/Demo/floor", staff=True).status_code, 200)

    def test_staff_cannot_reach_another_restaurants_data(self):
        other = Restaurant.objects.create(slug="other", name="Other")
        table = DiningTable.objects.create(restaurant=other, number=1)
        item = MenuItem.objects.create(restaurant=other, category="x", name="Soup", price=100)
        res = self.post(f"/api/session/{self._open(other, table)}/orders",
                        {"nickname": "Z", "items": [{"menu_item_id": item.id, "qty": 1}]})
        self.assertEqual(res.status_code, 201)
        order_item_id = res.json()["orders"][0]["items"][0]["id"]
        # Using the Demo restaurant's URL on the other restaurant's item must not work.
        self.assertEqual(self.set_status(order_item_id, "accepted").status_code, 404)

    def _open(self, restaurant, table):
        return TableSession.objects.create(restaurant=restaurant, table=table).token

    # ---------- the main flow ----------

    def test_full_table_to_bill_flow(self):
        token = self.join(5)
        self.assertEqual(self.floor_state(5), "seated")

        # Guest A orders food and a beer.
        res = self.order(token, "Amina", ("Nyama Choma", 1, "extra kachumbari"), ("Tusker Lager", 1, ""))
        self.assertEqual(res.status_code, 201, res.content)
        order_a = res.json()["orders"][0]["id"]
        self.assertEqual(self.floor_state(5), "new_order")

        # Nothing reaches the kitchen until staff accepts.
        self.assertEqual(self.kitchen("kitchen"), [])

        # Guest B, another phone, same table: more drinks, same bill.
        res = self.order(token, "Brian", ("Tusker Lager", 2, ""))
        self.assertEqual(res.status_code, 201)
        order_b = res.json()["orders"][1]["id"]
        self.assertEqual(res.json()["total"], 850 + 300 + 600)

        # One tap each.
        res = self.post(f"/api/staff/Demo/orders/{order_a}/accept", staff=True)
        self.assertEqual(res.json(), {"accepted": 2})
        res = self.post(f"/api/staff/Demo/orders/{order_b}/accept", staff=True)
        self.assertEqual(res.json(), {"accepted": 1})
        self.assertEqual(self.floor_state(5), "cooking")

        # Items are routed by station.
        kitchen, bar = self.kitchen("kitchen"), self.kitchen("bar")
        self.assertEqual([i["name"] for i in kitchen], ["Nyama Choma"])
        self.assertEqual(kitchen[0]["table_number"], 5)
        self.assertEqual(kitchen[0]["note"], "extra kachumbari")
        self.assertEqual(len(bar), 2)

        # Status cannot skip steps.
        nyama = kitchen[0]["id"]
        self.assertEqual(self.set_status(nyama, "ready").status_code, 409)

        # The kitchen cooks; the guest sees it.
        for status in ("preparing", "ready"):
            self.assertEqual(self.set_status(nyama, status).status_code, 200)
        guest = self.get(f"/api/session/{token}").json()
        statuses = {i["name"]: i["status"] for o in guest["orders"] for i in o["items"]}
        self.assertEqual(statuses["Nyama Choma"], "ready")
        self.assertEqual(self.floor_state(5), "cooking")  # drinks still being made

        for item in bar:
            for status in ("preparing", "ready"):
                self.set_status(item["id"], status)
        self.assertEqual(self.floor_state(5), "ready")

        for item in [*bar, kitchen[0]]:
            self.set_status(item["id"], "served")
        self.assertEqual(self.floor_state(5), "served")

        # Needs help: repeated taps make one call, and the floor view shows it.
        for _ in range(3):
            self.post(f"/api/session/{token}/call", {"reason": "water"})
        table = next(t for t in self.get("/api/staff/Demo/floor", staff=True).json()["tables"] if t["number"] == 5)
        self.assertEqual(table["state"], "help")
        self.assertEqual(len(table["calls"]), 1)
        self.post(f"/api/staff/Demo/calls/{table['calls'][0]['id']}/resolve", staff=True)
        self.assertEqual(self.floor_state(5), "served")

        # Bill, then staff confirms the payment.
        res = self.post(f"/api/session/{token}/bill")
        self.assertEqual(res.status_code, 200)
        self.assertIsNotNone(res.json()["bill_requested_at"])
        self.assertEqual(self.floor_state(5), "bill")
        session_id = res.json()["session_id"]
        res = self.post(f"/api/staff/Demo/sessions/{session_id}/close", {"payment_method": "mpesa"}, staff=True)
        self.assertEqual(res.json(), {"closed": True, "total": 1750, "payment_method": "mpesa"})
        self.assertEqual(self.floor_state(5), "free")

        # A closed bill cannot be added to, and the table can host new guests.
        self.assertEqual(self.order(token, "Amina", ("Pilau", 1, "")).status_code, 409)
        self.assertNotEqual(self.join(5), token)

    # ---------- edge cases ----------

    def test_sold_out_items_cannot_be_ordered(self):
        token = self.join(2)
        res = self.post(f"/api/staff/Demo/menu/{self.items['Pilau'].id}/availability",
                        {"available": False}, staff=True)
        self.assertEqual(res.status_code, 200)
        res = self.order(token, "Zawadi", ("Pilau", 1, ""))
        self.assertEqual(res.status_code, 409)
        self.assertIn("Pilau", res.json()["detail"])

    def test_cannot_request_a_bill_with_nothing_ordered(self):
        token = self.join(3)
        self.assertEqual(self.post(f"/api/session/{token}/bill").status_code, 409)

    def test_ordering_more_cancels_the_bill_request(self):
        token = self.join(4)
        self.order(token, "Amina", ("Pilau", 1, ""))
        self.post(f"/api/session/{token}/bill")
        self.assertEqual(self.floor_state(4), "bill")
        self.order(token, "Amina", ("Tusker Lager", 1, ""))
        self.assertNotEqual(self.floor_state(4), "bill")

    def test_cancelled_items_are_not_billed(self):
        token = self.join(6)
        res = self.order(token, "Amina", ("Pilau", 1, ""), ("Tusker Lager", 1, ""))
        item_id = res.json()["orders"][0]["items"][1]["id"]
        self.assertEqual(self.set_status(item_id, "cancelled").status_code, 200)
        self.assertEqual(self.get(f"/api/session/{token}").json()["total"], 450)

    def test_cannot_cancel_after_cooking_starts(self):
        token = self.join(7)
        res = self.order(token, "Amina", ("Pilau", 1, ""))
        order_id = res.json()["orders"][0]["id"]
        item_id = res.json()["orders"][0]["items"][0]["id"]
        self.post(f"/api/staff/Demo/orders/{order_id}/accept", staff=True)
        self.set_status(item_id, "preparing")
        self.assertEqual(self.set_status(item_id, "cancelled").status_code, 409)

    def test_bad_orders_are_rejected(self):
        token = self.join(1)
        self.assertEqual(self.post(f"/api/session/{token}/orders", {"nickname": "A", "items": []}).status_code, 422)
        self.assertEqual(self.order(token, "", ("Pilau", 1, "")).status_code, 422)
        too_many = {"nickname": "A", "items": [{"menu_item_id": self.items["Pilau"].id, "qty": 99}]}
        self.assertEqual(self.post(f"/api/session/{token}/orders", too_many).status_code, 422)
        unknown = {"nickname": "A", "items": [{"menu_item_id": 99999, "qty": 1}]}
        self.assertEqual(self.post(f"/api/session/{token}/orders", unknown).status_code, 422)

    def test_qr_links_contain_each_tables_key(self):
        links = self.get("/api/staff/Demo/qr-links", staff=True).json()["links"]
        self.assertEqual(len(links), 7)
        table5 = DiningTable.objects.get(restaurant=self.r, number=5)
        url = next(link["url"] for link in links if link["table"] == 5)
        self.assertTrue(url.endswith(f"/t/Demo/5?k={table5.qr_key}"))
