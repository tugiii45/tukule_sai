from django.contrib import admin

from . import models

admin.site.register(models.Restaurant)
admin.site.register(models.DiningTable)
admin.site.register(models.TableSession)
admin.site.register(models.WaiterCall)


@admin.register(models.MenuItem)
class MenuItemAdmin(admin.ModelAdmin):
    list_display = ("name", "category", "price", "station", "meal_times", "available")
    list_editable = ("price", "meal_times", "available")
    list_filter = ("restaurant", "category", "station")


class OrderItemInline(admin.TabularInline):
    model = models.OrderItem
    extra = 0


@admin.register(models.Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "nickname", "created_at")
    inlines = [OrderItemInline]

@admin.register(models.Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "phone", "amount", "status", "mpesa_receipt", "created_at")
    list_filter = ("status",)
    readonly_fields = ("created_at", "completed_at")
