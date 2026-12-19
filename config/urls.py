"""The project's main list of web addresses.

Everything for the bank is in bank/urls.py. /django-admin/ is Django's own
built-in admin site (for a superuser made with `python manage.py createsuperuser`);
it is separate from the bank's admin panel.
"""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("bank.urls")),
]
