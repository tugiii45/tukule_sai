from django.core.cache import cache
from django.test import TestCase, override_settings

from .assistant import combos_for, parse_message
from .models import MenuItem, Restaurant


class ParseTests(TestCase):
    def test_meal_budget_people(self):
        p = parse_message("lunch, 800 bob for 3 of us")
        self.assertEqual((p["meal"], p["budget"], p["people"], p["per_person"]), ("lunch", 800, 3, None))

    def test_k_suffix_and_each(self):
        p = parse_message("Supper 1.5k each, we are 2")
        self.assertEqual((p["meal"], p["budget"], p["people"], p["per_person"]), ("supper", 1500, 2, True))

    def test_thousands_separator_and_total(self):
        p = parse_message("dinner KES 1,500 in total for 4 people")
        self.assertEqual((p["meal"], p["budget"], p["people"], p["per_person"]), ("supper", 1500, 4, False))

    def test_swahili(self):
        p = parse_message("chakula cha mchana, nina 500 bob")
        self.assertEqual((p["meal"], p["budget"]), ("lunch", 500))

    def test_alone_and_snack(self):
        p = parse_message("just me, a snack under 150")
        self.assertEqual((p["meal"], p["budget"], p["people"]), ("snack", 150, 1))

    def test_bare_number_is_budget_not_people(self):
        self.assertEqual(parse_message("breakfast 200")["budget"], 200)
        self.assertIsNone(parse_message("breakfast 200")["people"])

    def test_chips(self):
        self.assertEqual(parse_message("Breakfast")["meal"], "breakfast")
        self.assertEqual(parse_message("KES 500")["budget"], 500)
        self.assertIs(parse_message("For all of us")["per_person"], False)
        self.assertIs(parse_message("Each")["per_person"], True)

    def test_nothing_found(self):
        p = parse_message("hello there")
        self.assertEqual((p["meal"], p["budget"], p["people"]), (None, None, None))


class ComboTests(TestCase):
    def test_combos_fit_budget_and_vary(self):
        items = [
            {"id": 1, "name": "Pilau", "price": 450, "category": "Mains"},
            {"id": 2, "name": "Ugali", "price": 300, "category": "Mains"},
            {"id": 3, "name": "Juice", "price": 200, "category": "Drinks"},
            {"id": 4, "name": "Tea", "price": 50, "category": "Drinks"},
        ]
        out = combos_for(items, 700)
        self.assertTrue(out)
        for total, combo in out:
            self.assertLessEqual(total, 700)
        mains = [max(c, key=lambda i: i["price"])["id"] for _, c in out]
        self.assertEqual(len(mains), len(set(mains)))
        self.assertEqual(combos_for(items, 20), [])


@override_settings(ALLOWED_HOSTS=["testserver"])
class AssistantApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.r = Restaurant.objects.create(slug="Demo", name="Demo")
        mk = lambda **kw: MenuItem.objects.create(restaurant=self.r, **kw)
        self.tea = mk(category="Drinks", name="Tea", price=50, meal_times="breakfast,snack")
        self.eggs = mk(category="Breakfast", name="Eggs", price=250, meal_times="breakfast")
        self.pilau = mk(category="Mains", name="Pilau", price=450, meal_times="lunch,supper")
        self.nyama = mk(category="Mains", name="Nyama", price=850, meal_times="supper")
        self.gone = mk(category="Mains", name="Sold out stew", price=400, meal_times="lunch", available=False)
        self.anytime = mk(category="Drinks", name="Water", price=100)

    def chat(self, message, context=None):
        return self.client.post("/api/r/Demo/assistant", {"message": message, "context": context or {}},
                                content_type="application/json")

    def test_asks_for_missing_details(self):
        r = self.chat("hi").json()
        self.assertEqual(r["suggestions"], [])
        self.assertIn("Lunch", r["quick_replies"])
        r = self.chat("lunch").json()
        self.assertIn("budget", r["reply"].lower())
        self.assertEqual(r["context"]["meal"], "lunch")

    def test_suggests_only_matching_available_items_within_budget(self):
        r = self.chat("lunch 600 bob").json()
        self.assertTrue(r["suggestions"])
        for s in r["suggestions"]:
            self.assertLessEqual(s["total"], 600)
            names = {i["name"] for i in s["items"]}
            self.assertNotIn("Sold out stew", names)
            self.assertNotIn("Eggs", names)  # breakfast only
            self.assertNotIn("Nyama", names)  # supper only
            for item in s["items"]:
                self.assertEqual(item["price"], MenuItem.objects.get(pk=item["menu_item_id"]).price)

    def test_group_asks_each_or_total_then_scales(self):
        r = self.chat("supper 1800 for 3 of us").json()
        self.assertEqual(r["suggestions"], [])
        self.assertIn("Each", r["quick_replies"])
        r2 = self.chat("For all of us", r["context"]).json()
        self.assertTrue(r2["suggestions"])
        for s in r2["suggestions"]:
            self.assertLessEqual(s["total"], 1800)
            self.assertTrue(all(i["qty"] == 3 for i in s["items"]))
        r3 = self.chat("Each", r["context"]).json()
        self.assertTrue(any(s["total"] > 1800 for s in r3["suggestions"]))

    def test_nothing_fits(self):
        r = self.chat("snack 20 bob").json()
        self.assertEqual(r["suggestions"], [])
        self.assertIn("cheapest", r["reply"])

    def test_bad_input(self):
        self.assertEqual(self.chat("   ").status_code, 422)
        self.assertEqual(self.client.post("/api/r/Nope/assistant", {"message": "hi"}, content_type="application/json").status_code, 404)
        r = self.chat("lunch 500", {"budget": "lots", "meal": "<script>", "people": -5, "per_person": "yes"})
        self.assertEqual(r.status_code, 200)

    def test_more_shows_next_page(self):
        for n in range(8):
            MenuItem.objects.create(restaurant=self.r, category=f"C{n}", name=f"X{n}", price=100 + n * 40, meal_times="lunch")
        first = self.chat("lunch 800").json()
        again = self.chat("show me more", first["context"]).json()
        self.assertTrue(again["suggestions"])
        self.assertNotEqual(first["suggestions"][0]["items"], again["suggestions"][0]["items"])
