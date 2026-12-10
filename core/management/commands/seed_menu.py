"""Adds a starter Kenyan menu to a restaurant. Safe to run again: dishes that already exist
(same name) are left alone, so your own prices and edits are never overwritten.

    python manage.py seed_menu Menya
"""

from django.core.management.base import BaseCommand, CommandError

from core.models import MenuItem, Restaurant

# category, name, description, price (KES), station, emoji, meal times
MENU = [
    ("Breakfast", "Mandazi & Chai", "Two soft coconut mandazi with a cup of spiced milk tea", 150, "kitchen", "🍵", "breakfast,snack"),
    ("Breakfast", "Eggs & Toast", "Two eggs your way, buttered toast and tea", 280, "kitchen", "🍳", "breakfast"),
    ("Breakfast", "Full Kenyan Breakfast", "Eggs, sausage, arrowroot, toast and a hot drink", 450, "kitchen", "🥞", "breakfast"),
    ("Breakfast", "Uji wa Wimbi", "Warm millet porridge, lightly sweetened", 100, "kitchen", "🥣", "breakfast"),
    ("Mains", "Ugali Nyama Choma", "Charcoal-grilled goat with ugali and kachumbari", 850, "kitchen", "🍖", "lunch,supper"),
    ("Mains", "Pilau Beef", "Spiced rice slow-cooked with tender beef and a side of kachumbari", 450, "kitchen", "🍛", "lunch,supper"),
    ("Mains", "Ugali Sukuma & Beef Stew", "Ugali with sautéed sukuma wiki and beef stew", 380, "kitchen", "🥬", "lunch,supper"),
    ("Mains", "Chapati Beans", "Two soft layered chapatis with coconut beans", 250, "kitchen", "🫓", "lunch,supper"),
    ("Mains", "Githeri Special", "Maize and beans fried with onions, tomatoes and avocado", 300, "kitchen", "🌽", "lunch,supper"),
    ("Mains", "Tilapia Fry", "Whole tilapia deep fried, served with ugali and kachumbari", 750, "kitchen", "🐟", "lunch,supper"),
    ("Mains", "Chicken Stew & Rice", "Home-style chicken stew over steamed rice", 550, "kitchen", "🍗", "lunch,supper"),
    ("Mains", "Biryani", "Fragrant coastal rice layered with chicken and spices", 600, "kitchen", "🍚", "lunch,supper"),
    ("Sides", "Kachumbari", "Fresh tomato, onion and coriander salad", 80, "kitchen", "🥗", "lunch,supper"),
    ("Sides", "Sukuma Wiki", "Collard greens sautéed with onions and tomato", 100, "kitchen", "🥬", "lunch,supper"),
    ("Sides", "Chips", "Crispy golden fries", 200, "kitchen", "🍟", "lunch,supper,snack"),
    ("Snacks", "Samosa (2 pieces)", "Crispy pastry filled with spiced beef", 100, "kitchen", "🥟", "snack,breakfast"),
    ("Snacks", "Bhajia", "Spiced potato fritters with tamarind sauce", 250, "kitchen", "🥔", "snack"),
    ("Snacks", "Smokie Pasua", "Smoked sausage split and served with kachumbari", 120, "kitchen", "🌭", "snack"),
    ("Snacks", "Mutura", "Grilled Kenyan sausage, a street-food favourite", 150, "kitchen", "🌭", "snack"),
    ("Drinks", "Fresh Passion Juice", "Pressed to order, no added water", 200, "bar", "🥤", ""),
    ("Drinks", "Dawa", "Ginger, lemon and honey with a splash of vodka", 350, "bar", "🍯", ""),
    ("Drinks", "Soda (300ml)", "Coca-Cola, Fanta or Sprite, served cold", 100, "bar", "🥤", ""),
    ("Drinks", "Mineral Water (500ml)", "Still bottled water", 80, "bar", "💧", ""),
    ("Drinks", "Tusker Lager", "500ml, served cold", 300, "bar", "🍺", ""),
    ("Drinks", "Kenyan Tea", "Strong, milky and spiced, served hot", 80, "bar", "☕", "breakfast,snack"),
    ("Drinks", "Coffee", "Fresh Kenyan coffee, black or with milk", 150, "bar", "☕", "breakfast,snack"),
]


class Command(BaseCommand):
    help = "Add a starter Kenyan menu to a restaurant (existing dishes are never changed)."

    def add_arguments(self, parser):
        parser.add_argument("slug", help="The restaurant slug, for example Menya (capital letters matter).")

    def handle(self, *args, slug, **options):
        try:
            restaurant = Restaurant.objects.get(slug=slug)
        except Restaurant.DoesNotExist:
            names = ", ".join(Restaurant.objects.values_list("slug", flat=True)) or "none yet"
            raise CommandError(f"No restaurant with slug '{slug}'. Existing slugs: {names}")
        added = 0
        for category, name, description, price, station, emoji, meals in MENU:
            _, created = MenuItem.objects.get_or_create(
                restaurant=restaurant, name=name,
                defaults=dict(category=category, description=description, price=price,
                              station=station, emoji=emoji, meal_times=meals),
            )
            added += created
        self.stdout.write(self.style.SUCCESS(f"{restaurant.name}: added {added} dishes, skipped {len(MENU) - added} that already existed."))
