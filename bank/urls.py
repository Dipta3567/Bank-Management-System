"""Which web address opens which view (Python: the menu numbers in main.py)."""

from django.urls import path

from . import views

app_name = "bank"   # so templates can write {% url 'bank:home' %}

urlpatterns = [
    path("", views.home, name="home"),
    path("setup/", views.first_admin, name="first_admin"),
    path("sign-out/", views.sign_out, name="sign_out"),
    path("customer/", views.customer_entry, name="customer"),
    path("customer/dashboard/", views.customer_dashboard, name="customer_dashboard"),
    path("bank-admin/", views.admin_entry, name="admin"),
    path("bank-admin/dashboard/", views.admin_dashboard, name="admin_dashboard"),
    path("bank-admin/customers/<int:pk>/delete/", views.delete_customer, name="delete_customer"),
]
