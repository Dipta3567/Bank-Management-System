"""A data migration: puts the bank's one row (Python: ab = Bank("AB")) into the
'bank' table, so it is there from the start."""

from django.conf import settings
from django.db import migrations


def create_bank(apps, schema_editor):
    Bank = apps.get_model("bank", "Bank")
    Bank.objects.get_or_create(pk=1, defaults={"name": settings.BANK_NAME})


class Migration(migrations.Migration):
    dependencies = [("bank", "0001_initial")]
    operations = [migrations.RunPython(create_bank, migrations.RunPython.noop)]
