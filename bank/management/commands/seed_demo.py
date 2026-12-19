"""
python manage.py seed_demo            fill the bank with made-up demo accounts
python manage.py seed_demo --reset    delete everything in the bank, then add the demo again
python manage.py seed_demo --empty    delete everything in the bank and leave it empty

All names, emails and phone numbers here are made up. (The test accounts at the
bottom of the original main.py were not copied.) Django superusers made with
createsuperuser are never deleted by this command.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction as db_transaction
from django.utils import timezone

from bank import services
from bank.models import Bank, BankAdmin, Customer, Transaction

User = get_user_model()

DEMO_ADMIN = {"name": "Nadia Rahman", "email": "admin@example.com", "phone": "01700-000100",
              "address": "Agrabad, Chattogram", "password": "admin123"}
DEMO_PASSWORD = "demo1234"
DEMO_CUSTOMERS = [
    {"name": "Arif Hossain", "email": "arif@example.com", "phone": "01700-000101",
     "address": "Dhanmondi, Dhaka", "account_type": "Savings", "deposit": 25000},
    {"name": "Farhana Akter", "email": "farhana@example.com", "phone": "01700-000102",
     "address": "Nasirabad, Chattogram", "account_type": "Savings", "deposit": 12000},
    {"name": "Tanvir Ahmed", "email": "tanvir@example.com", "phone": "01700-000103",
     "address": "Shaheb Bazar, Rajshahi", "account_type": "Current", "deposit": 50000},
    {"name": "Sadia Islam", "email": "sadia@example.com", "phone": "01700-000104",
     "address": "Sonadanga, Khulna", "account_type": "Savings", "deposit": 8000},
    {"name": "Rakib Hasan", "email": "rakib@example.com", "phone": "01700-000105",
     "address": "Zindabazar, Sylhet", "account_type": "Savings", "deposit": 0},
]


class Command(BaseCommand):
    help = "Fill the bank with made-up demo accounts (or wipe it with --reset / --empty)."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--reset", action="store_true", help="Delete everything in the bank, then add the demo.")
        group.add_argument("--empty", action="store_true", help="Delete everything in the bank and add nothing.")
        parser.add_argument("--yes", action="store_true", help="Don't ask before deleting.")

    def handle(self, *args, **opts):
        if opts["reset"] or opts["empty"]:
            if not opts["yes"]:
                answer = input("This deletes every customer, bank admin and transaction. Type yes to go on: ")
                if answer.strip().lower() != "yes":
                    raise CommandError("Nothing was deleted.")
            self.wipe()
            self.stdout.write("The bank is empty now.")
            if opts["empty"]:
                self.stdout.write("Open the site and create the first admin, or run seed_demo to add the demo.")
                return

        taken = User.objects.filter(username__in=[DEMO_ADMIN["email"]] + [c["email"] for c in DEMO_CUSTOMERS])
        if taken.exists():
            raise CommandError("Some demo emails already have accounts, so nothing was added. "
                               "Run  python manage.py seed_demo --reset  to start the demo again.")
        self.seed()
        self.stdout.write(self.style.SUCCESS("Demo bank ready."))
        self.stdout.write(f"  Admin:     {DEMO_ADMIN['email']} / {DEMO_ADMIN['password']}")
        self.stdout.write(f"  Customers: {', '.join(c['email'] for c in DEMO_CUSTOMERS)} / {DEMO_PASSWORD}")

    @db_transaction.atomic
    def wipe(self):
        Transaction.objects.all().delete()
        user_ids = list(Customer.objects.values_list("user_id", flat=True)) + \
            list(BankAdmin.objects.values_list("user_id", flat=True))
        User.objects.filter(pk__in=user_ids, is_superuser=False).delete()
        Customer.objects.all().delete()
        BankAdmin.objects.all().delete()
        Bank.objects.update_or_create(pk=1, defaults={"loan_permission": True, "withdraw_permission": True})

    @db_transaction.atomic
    def seed(self):
        now = timezone.now()

        def at(days_ago):
            return now - timedelta(days=days_ago)

        def dated(days_ago, action):
            """Run one action and give its transactions a date in the past,
            so the history looks lived-in."""
            last = Transaction.objects.order_by("-id").values_list("id", flat=True).first() or 0
            result = action()
            if not result.ok:
                raise CommandError(f"Demo step failed: {result.message}")
            Transaction.objects.filter(id__gt=last).update(date=at(days_ago))

        Bank.get()
        admin = services.create_bank_admin(DEMO_ADMIN["name"], DEMO_ADMIN["email"], DEMO_ADMIN["phone"],
                                           DEMO_ADMIN["address"], DEMO_ADMIN["password"])
        BankAdmin.objects.filter(pk=admin.pk).update(created=at(30))

        people = []
        for c in DEMO_CUSTOMERS:
            customer = services.open_customer(c["name"], c["email"], c["phone"], c["address"],
                                              c["account_type"], DEMO_PASSWORD)
            Customer.objects.filter(pk=customer.pk).update(created=at(30))
            if c["deposit"]:
                dated(20, lambda customer=customer, amount=c["deposit"]: customer.deposit(amount))
            people.append(customer)

        arif, farhana, tanvir, sadia, _rakib = people
        dated(12, lambda: arif.transfer(2000, farhana.account))
        dated(10, lambda: arif.take_loan(10000))
        dated(4, lambda: arif.pay_loan(3000, Customer.CASH))
        dated(6, lambda: tanvir.withdraw(5000))
        dated(2, lambda: sadia.transfer(1500, tanvir.account))
