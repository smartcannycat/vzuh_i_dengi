"""Django admin registrations for catalog models."""

from django.contrib import admin

from backend.catalog.models import Branch, Dish, DishRoute, Workshop


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "timezone", "is_active", "updated_at")
    list_filter = ("is_active", "timezone")
    search_fields = ("code", "name")
    readonly_fields = ("created_at", "updated_at")


@admin.register(Workshop)
class WorkshopAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "default_warehouse_1c", "menu_type_1c", "is_active")
    list_filter = ("is_active",)
    search_fields = ("code", "name", "default_warehouse_1c")
    readonly_fields = ("created_at", "updated_at")


@admin.register(Dish)
class DishAdmin(admin.ModelAdmin):
    list_display = (
        "sku_code",
        "name",
        "subcat",
        "price_kopecks",
        "cost_kopecks",
        "popular",
        "is_active",
    )
    list_filter = ("subcat", "popular", "is_active", "cost_is_estimated")
    search_fields = ("sku_code", "name", "subcat")
    readonly_fields = ("created_at", "updated_at")


@admin.register(DishRoute)
class DishRouteAdmin(admin.ModelAdmin):
    list_display = (
        "branch",
        "dish",
        "workshop",
        "warehouse_1c",
        "effective_from",
        "effective_to",
    )
    list_filter = ("branch", "workshop")
    search_fields = ("dish__sku_code", "dish__name", "onec_nomenclature_code")
    autocomplete_fields = ("branch", "dish", "workshop")
    readonly_fields = ("created_at", "updated_at")
