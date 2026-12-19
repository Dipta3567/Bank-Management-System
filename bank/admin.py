"""Shows the bank's tables in Django's built-in admin site (/django-admin/).
Only for a Django superuser, to look inside the database while learning.
The bank's own admins use the admin panel at /bank-admin/."""

from django.contrib import admin

from .models import Bank, BankAdmin, Customer, Transaction


@admin.register(Bank)
class BankSiteAdmin(admin.ModelAdmin):
    list_display = ("name", "loan_permission", "withdraw_permission")


@admin.register(Customer)
class CustomerSiteAdmin(admin.ModelAdmin):
    list_display = ("name", "account", "account_type", "balance", "loan", "loan_count", "loan_permission")
    search_fields = ("name", "account", "user__email")


@admin.register(BankAdmin)
class BankAdminSiteAdmin(admin.ModelAdmin):
    list_display = ("name", "phone", "created")


@admin.register(Transaction)
class TransactionSiteAdmin(admin.ModelAdmin):
    list_display = ("date", "customer", "kind", "amount", "other_account", "balance_after")
    list_filter = ("kind",)
