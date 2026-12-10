import secrets

from django.db import models
from django.db.models import Q
from django.utils import timezone


def new_qr_key():
    return secrets.token_urlsafe(9)


def new_session_token():
    return secrets.token_urlsafe(16)


class Restaurant(models.Model):
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=120)
    wifi_name = models.CharField(max_length=80, blank=True)
    wifi_password = models.CharField(max_length=80, blank=True)

    def __str__(self):
        return self.name


class DiningTable(models.Model):
    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="tables")
    number = models.PositiveIntegerField()
    # Secret in this table's QR code, so nobody can order from home with a guessed URL.
    qr_key = models.CharField(max_length=40, default=new_qr_key)

    class Meta:
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(fields=["restaurant", "number"], name="unique_table_number_per_restaurant")
        ]

    def __str__(self):
        return f"{self.restaurant.name} - Table {self.number}"


class MenuItem(models.Model):
    class Station(models.TextChoices):
        KITCHEN = "kitchen", "Kitchen"
        BAR = "bar", "Bar"

    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE, related_name="menu_items")
    category = models.CharField(max_length=60)
    name = models.CharField(max_length=120)
    description = models.CharField(max_length=300, blank=True)
    price = models.PositiveIntegerField(help_text="Whole KES")
    photo_url = models.URLField(blank=True)
    emoji = models.CharField(max_length=8, blank=True, default="🍽️")
    station = models.CharField(max_length=20, choices=Station.choices, default=Station.KITCHEN)
    available = models.BooleanField(default=True)
    meal_times = models.CharField(
        max_length=60, blank=True,
        help_text="For the 'Help me choose' assistant. Any of breakfast, lunch, supper, snack, "
                  "separated by commas, for example: breakfast,snack. Leave blank for any time.",
    )

    MEAL_TIMES = ("breakfast", "lunch", "supper", "snack")

    def meals(self):
        """The meal times this dish suits. Empty means any time."""
        return {m.strip().lower() for m in self.meal_times.split(",") if m.strip().lower() in self.MEAL_TIMES}

    def __str__(self):
        return self.name


class TableSession(models.Model):
    """Opens when guests sit down, closes when the bill is paid.
    Every phone that scans the QR joins the same session: one table, one bill."""

    class Payment(models.TextChoices):
        CASH = "cash", "Cash"
        CARD = "card", "Card"
        MPESA = "mpesa", "M-Pesa"
        AIRTEL = "airtel", "Airtel Money"

    restaurant = models.ForeignKey(Restaurant, on_delete=models.CASCADE)
    table = models.ForeignKey(DiningTable, on_delete=models.CASCADE, related_name="sessions")
    token = models.CharField(max_length=60, unique=True, default=new_session_token)
    opened_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    bill_requested_at = models.DateTimeField(null=True, blank=True)
    payment_method = models.CharField(max_length=20, choices=Payment.choices, blank=True)

    class Meta:
        constraints = [
            # The database itself guarantees at most one open session per table.
            models.UniqueConstraint(
                fields=["table"], condition=Q(closed_at__isnull=True), name="one_open_session_per_table"
            )
        ]

    def __str__(self):
        return f"Table {self.table.number} session #{self.pk}"


class Order(models.Model):
    """One 'send to kitchen' from one phone. Status lives on each item."""

    session = models.ForeignKey(TableSession, on_delete=models.CASCADE, related_name="orders")
    nickname = models.CharField(max_length=30)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["id"]


class OrderItem(models.Model):
    class Status(models.TextChoices):
        PLACED = "placed", "Placed"
        ACCEPTED = "accepted", "Accepted"
        PREPARING = "preparing", "Preparing"
        READY = "ready", "Ready"
        SERVED = "served", "Served"
        CANCELLED = "cancelled", "Cancelled"

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    menu_item = models.ForeignKey(MenuItem, on_delete=models.PROTECT)
    # Snapshots, so later menu edits never rewrite old bills.
    name = models.CharField(max_length=120)
    price = models.PositiveIntegerField()
    station = models.CharField(max_length=20, choices=MenuItem.Station.choices)
    qty = models.PositiveIntegerField(default=1)
    note = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PLACED, db_index=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]


class WaiterCall(models.Model):
    session = models.ForeignKey(TableSession, on_delete=models.CASCADE, related_name="calls")
    reason = models.CharField(max_length=20, default="assistance")
    created_at = models.DateTimeField(default=timezone.now)
    resolved_at = models.DateTimeField(null=True, blank=True)


class Payment(models.Model):
    """One M-Pesa STK Push attempt for a table's bill."""

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting for the customer"
        SUCCEEDED = "succeeded", "Paid"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled by customer"
        REVIEW = "review", "Needs staff review"

    session = models.ForeignKey(TableSession, on_delete=models.CASCADE, related_name="payments")
    phone = models.CharField(max_length=15)
    amount = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    checkout_request_id = models.CharField(max_length=100, unique=True, null=True, blank=True)
    merchant_request_id = models.CharField(max_length=100, blank=True)
    mpesa_receipt = models.CharField(max_length=30, blank=True)
    result_code = models.IntegerField(null=True, blank=True)
    result_desc = models.CharField(max_length=300, blank=True)
    note = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["session"], condition=Q(status="pending"), name="one_pending_payment_per_session"
            )
        ]

    def __str__(self):
        return f"{self.status} KES {self.amount} ({self.mpesa_receipt or 'no receipt'})"
