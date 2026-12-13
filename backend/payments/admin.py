from django.contrib import admin

from .models import CollectionAccount, Reconciliation, WebhookEvent


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ["event_id", "event_type", "status", "processing_attempts", "created_at"]
    list_filter = ["status", "event_type"]
    search_fields = ["event_id"]
    readonly_fields = [f.name for f in WebhookEvent._meta.fields]


@admin.register(CollectionAccount)
class CollectionAccountAdmin(admin.ModelAdmin):
    list_display = ["reference", "user", "status", "bank_name", "account_number", "created_at"]
    list_filter = ["status"]
    readonly_fields = [f.name for f in CollectionAccount._meta.fields]


@admin.register(Reconciliation)
class ReconciliationAdmin(admin.ModelAdmin):
    list_display = ["collection_account", "date", "status", "ledger_total", "provider_available",
                    "provider_in_transit", "difference"]
    list_filter = ["status", "date"]
    readonly_fields = [f.name for f in Reconciliation._meta.fields]
