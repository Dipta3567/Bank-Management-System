"""
Tests for AB Bank.   Run:  python manage.py test

Django makes a separate empty test database (test_ab_bank), runs every test in
it, and deletes it at the end, so your real data is never touched.

Part 1 replays test_data/original-python-outputs.json: what the ORIGINAL Python
classes did on 9 scenarios, recorded step by step. The Django app must end in the
same state after every step, except on the two steps where the Python was wrong.
Part 2 checks the rules and fixes. Part 3 opens the pages like a browser would.
"""

import json
from io import StringIO
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, TestCase
from django.urls import reverse

from . import services
from .forms import AmountForm, CustomerForm
from .models import LOANS_PER_CYCLE, MAX_AMOUNT, Bank, BankAdmin, Customer, Transaction, tk

User = get_user_model()
PY = json.loads((Path(__file__).parent / "test_data" / "original-python-outputs.json").read_text())
PASSWORD = "Practice-pass-42"


def make_customer(i, deposit=0):
    c = services.open_customer(f"Customer {i}", f"c{i}@test.example", "01700000000", "Test road",
                               Customer.SAVINGS, PASSWORD)
    if deposit:
        assert c.deposit(deposit).ok
    return c


def make_admin(i=0):
    return services.create_bank_admin(f"Admin {i}", f"admin{i}@test.example", "01700000000", "Test road", PASSWORD)


def snap(c):
    """Same shape as snap() in the Python recording harness."""
    c.refresh_from_db()
    rows = list(c.transactions.order_by("id"))

    def amounts(kind):
        return [t.amount for t in rows if t.kind == kind]

    return {"balance": c.balance, "owed": c.loan, "loanCount": c.loan_count,
            "deposit": amounts("deposit"), "withdraw": amounts("withdraw"),
            "transfer_out": amounts("transfer_out"), "transfer_in": amounts("transfer_in"),
            "loan": amounts("loan"), "loan_payment": amounts("loan_payment")}


# Steps where the app is meant to differ, because the Python had a bug there.
FIXED_STEPS = {
    "loan_on_loan:2": "Python let the 2nd loan be 2 x a balance that already held the 1st loan",
    "loan_permission_off:2": "Python's take_loan printed 'Rejected' and then gave the loan anyway",
}


class ComparedWithOriginalPython(TestCase):
    def test_every_scenario_matches_python_step_by_step(self):
        for name, steps in PY.items():
            if name.startswith("_"):
                continue
            with self.subTest(scenario=name):
                Customer.objects.all().delete()
                User.objects.all().delete()
                cs = [make_customer(f"{name}-0"), make_customer(f"{name}-1")]
                before = [snap(c) for c in cs]
                for i, s in enumerate(steps):
                    who, op, *args = s["step"]
                    c = cs[who]
                    c.refresh_from_db()
                    if op == "deposit":
                        c.deposit(args[0])
                    elif op == "withdraw":
                        c.withdraw(args[0])
                    elif op == "transfer":
                        c.transfer(args[0], "1000000000" if args[1] == "missing" else cs[args[1]].account)
                    elif op in ("loan", "loanDirect"):
                        c.take_loan(args[0])
                    elif op == "paycash":
                        c.pay_loan(args[0], Customer.CASH)
                    elif op == "setLoanPermissionOff":
                        Customer.objects.filter(pk=c.pk).update(loan_permission=False)
                    now = [snap(x) for x in cs]
                    key = f"{name}:{i}"
                    if key in FIXED_STEPS:
                        self.assertEqual(now, before, f"step {i} should be refused ({FIXED_STEPS[key]})")
                        self.assertNotEqual(s["customers"], before, f"Python really changed state at step {i}")
                    else:
                        self.assertEqual(now, s["customers"], f"{name} step {i} {s['step']} differs from Python")
                    before = now

    def test_bank_totals_match_python(self):
        cs = [make_customer(i, 1000 * (i + 1)) for i in range(3)]
        cs[0].take_loan(500)
        cs[2].take_loan(4000)
        bank = Bank.get()
        self.assertEqual(bank.total_balance(), PY["_bank"]["totalBalance"])
        self.assertEqual(bank.total_loan(), PY["_bank"]["totalLoan"])

    def test_python_allowed_a_duplicate_email_django_refuses_it(self):
        self.assertTrue(PY["_bank"]["duplicateEmailAdded"])
        self.assertFalse(PY["_bank"]["duplicateCanLogin"])
        make_customer(1)
        form = CustomerForm(data={"name": "Someone", "email": " C1@Test.Example ", "phone": "01700000000",
                                  "address": "Road", "account_type": "Savings",
                                  "password1": PASSWORD, "password2": PASSWORD})
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_account_numbers_are_always_10_digits_and_unique(self):
        self.assertGreater(PY["_accounts"]["shorterThan10Digits"], 0)  # the Python bug really happened
        numbers = [make_customer(i).account for i in range(60)]
        for n in numbers:
            self.assertRegex(n, r"^[1-9]\d{9}$")
        self.assertEqual(len(set(numbers)), len(numbers))


class MoneyRules(TestCase):
    def setUp(self):
        self.a = make_customer("a", 10000)
        self.b = make_customer("b")

    def test_amount_form_reads_commas_and_refuses_bad_input(self):
        good = {"1500": 1500, "1,500": 1500, " 2 000 ": 2000, "10,000,000": MAX_AMOUNT}
        for text, value in good.items():
            f = AmountForm(data={"amount": text})
            self.assertTrue(f.is_valid(), text)
            self.assertEqual(f.cleaned_data["amount"], value)
        for text in ["", "abc", "12.5", "-5", "0", "10000001", "1e5", "١٥٠٠"]:
            self.assertFalse(AmountForm(data={"amount": text}).is_valid(), text)

    def test_methods_check_amounts_themselves(self):
        for bad in [0, -5, MAX_AMOUNT + 1, 2.5, "100", True]:
            self.assertFalse(self.a.deposit(bad).ok, bad)
        self.assertEqual(snap(self.a)["deposit"], [10000])

    def test_withdraw_switch_and_zero_balance(self):
        r = self.b.withdraw(100)
        self.assertFalse(r.ok)
        self.assertIn("balance is 0", r.message)        # one clear message (bug 6)
        Bank.objects.filter(pk=1).update(withdraw_permission=False)
        r = self.a.withdraw(100)
        self.assertFalse(r.ok)
        self.assertIn("paused", r.message)
        self.assertNotIn("BANKRUPT", r.message)         # bug 22
        self.assertTrue(self.a.deposit(100).ok)          # deposits still work
        self.assertTrue(self.a.transfer(100, self.b.account).ok)  # and transfers

    def test_transfer_checks(self):
        self.assertFalse(self.a.transfer(100, self.a.account).ok)     # yourself
        self.assertFalse(self.a.transfer(100, "12345").ok)            # not 10 digits
        self.assertFalse(self.a.transfer(100, "1000000000").ok)       # nobody
        self.assertIn("10 digits", self.a.transfer(100, "١٢٣٤٥٦٧٨٩٠").message)  # ASCII digits only
        self.assertFalse(self.a.transfer(20000, self.b.account).ok)   # too much
        r = self.a.transfer(2500, self.b.account.replace("", " ").strip())
        self.assertTrue(r.ok, r.message)
        self.assertEqual(snap(self.a)["balance"], 7500)
        self.assertEqual(snap(self.b)["balance"], 2500)
        t = self.b.transactions.get()
        self.assertEqual((t.kind, t.other_account, t.balance_after), ("transfer_in", self.a.account, 2500))

    def test_loan_limit_counts_only_your_own_money(self):
        c = make_customer("loan", 1000)
        self.assertEqual(c.max_loan(), 2000)
        self.assertTrue(c.take_loan(2000).ok)
        self.assertEqual(c.max_loan(), 0)                 # Python would allow 6,000 more (bug 3)
        self.assertFalse(c.take_loan(1).ok)
        c.deposit(1000)
        self.assertEqual(c.max_loan(), 2000)              # own money 2,000 -> 4,000 total, 2,000 owed

    def test_two_loans_then_pay_back_to_borrow_again(self):
        self.assertTrue(self.a.take_loan(1000).ok)
        self.assertTrue(self.a.take_loan(1000).ok)
        r = self.a.take_loan(1000)
        self.assertFalse(r.ok)
        self.assertIn("both loans", r.message)
        self.assertTrue(self.a.pay_loan(2000).ok)
        self.assertEqual(self.a.loan_count, LOANS_PER_CYCLE)
        self.assertTrue(self.a.take_loan(1000).ok)

    def test_loan_switches(self):
        Customer.objects.filter(pk=self.a.pk).update(loan_permission=False)
        self.a.refresh_from_db()
        self.assertFalse(self.a.take_loan(100).ok)        # bug 4
        Customer.objects.filter(pk=self.a.pk).update(loan_permission=True)
        Bank.objects.filter(pk=1).update(loan_permission=False)
        self.a.refresh_from_db()
        r = self.a.take_loan(100)
        self.assertFalse(r.ok)
        self.assertIn("stopped giving loans", r.message)
        self.assertEqual(snap(self.a)["loan"], [])

    def test_pay_loan_from_balance(self):
        self.a.take_loan(4000)                       # balance 14,000, owes 4,000
        self.assertFalse(self.b.pay_loan(100).ok)    # owes nothing
        self.assertFalse(self.a.pay_loan(5000, Customer.FROM_BALANCE).ok)  # more than owed
        self.assertTrue(self.a.pay_loan(1500, Customer.FROM_BALANCE).ok)
        s = snap(self.a)
        self.assertEqual((s["balance"], s["owed"]), (12500, 2500))
        self.assertTrue(self.a.pay_loan(2500, Customer.FROM_BALANCE).ok)
        s = snap(self.a)
        self.assertEqual((s["balance"], s["owed"], s["loanCount"]), (10000, 0, 2))

    def test_history_is_newest_first_and_filters(self):
        self.a.withdraw(500)
        self.a.transfer(1000, self.b.account)
        kinds = [t.kind for t in self.a.history()]
        self.assertEqual(kinds, ["transfer_out", "withdraw", "deposit"])
        self.assertEqual([t.amount for t in self.a.history("withdraw")], [500])
        self.assertEqual([t.balance_after for t in self.a.history()], [8500, 9500, 10000])


class PasswordsAndSignIn(TestCase):
    def setUp(self):
        cache.clear()
        self.c = make_customer("s", 0)

    def test_passwords_are_only_stored_as_hashes(self):
        stored = User.objects.get(username="cs@test.example").password
        self.assertTrue(stored.startswith("pbkdf2_sha256$"))
        self.assertNotIn(PASSWORD, stored)

    def test_signup_form_checks_details_and_password(self):
        base = {"name": "  New   Person ", "email": "New@Example.com", "phone": "+880 1700-000000",
                "address": "Road 1", "account_type": "Current", "password1": PASSWORD, "password2": PASSWORD}
        f = CustomerForm(data=base)
        self.assertTrue(f.is_valid(), f.errors)
        self.assertEqual(f.cleaned_data["name"], "New Person")
        self.assertEqual(f.cleaned_data["email"], "new@example.com")
        bad = {
            "email": "no-at-sign", "phone": "call me", "account_type": "Cuurent",
            "password2": "something-else", "name": "",
        }
        for field, value in bad.items():
            with self.subTest(field=field):
                f = CustomerForm(data={**base, field: value})
                self.assertFalse(f.is_valid())
        for weak in ["", "short1", "12345678", "password"]:
            f = CustomerForm(data={**base, "password1": weak, "password2": weak})
            self.assertFalse(f.is_valid(), weak)        # bug 14

    def test_sign_in_ignores_capitals_and_spaces_and_checks_the_role(self):
        person, error = services.sign_in("customer", "cs@test.example", PASSWORD)
        self.assertEqual(person, self.c)
        person, error = services.sign_in("admin", "cs@test.example", PASSWORD)
        self.assertIsNone(person)                       # a customer is not an admin

    def test_three_wrong_tries_then_a_30_second_wait(self):
        with mock.patch("bank.services.time.time", return_value=1000.0):
            for left in (2, 1):
                _, error = services.sign_in("customer", "cs@test.example", "wrong")
                self.assertIn(f"{left} ", error)
            _, error = services.sign_in("customer", "cs@test.example", "wrong")
            self.assertIn("wait 30 seconds", error)
            person, error = services.sign_in("customer", "cs@test.example", PASSWORD)
            self.assertIsNone(person)                   # even the right password waits
        with mock.patch("bank.services.time.time", return_value=1031.0):
            person, _ = services.sign_in("customer", "cs@test.example", PASSWORD)
            self.assertEqual(person, self.c)


class Pages(TestCase):
    """Opens the pages with Django's test browser (it runs the views and templates,
    but it is not a real browser, so nothing is drawn on a screen)."""

    def setUp(self):
        cache.clear()
        self.admin = make_admin()
        self.c = make_customer("p", 5000)
        self.other = make_customer("q")

    def sign_in(self, who):
        self.client.force_login(who.user)

    def test_home_and_sign_in_pages_open(self):
        for name in ["bank:home", "bank:customer", "bank:admin"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        r = self.client.get(reverse("bank:customer") + "?tab=signup")
        self.assertContains(r, "Open the account")

    def test_customer_sign_in_and_wrong_panel(self):
        r = self.client.post(reverse("bank:customer"), {"action": "signin", "email": " CP@test.example",
                                                        "password": PASSWORD})
        self.assertRedirects(r, reverse("bank:customer_dashboard"))
        self.client.logout()
        r = self.client.post(reverse("bank:admin"), {"action": "signin", "email": "cp@test.example",
                                                     "password": PASSWORD})
        self.assertContains(r, "Wrong email or password for an admin account")

    def test_sign_up_shows_the_new_account_number(self):
        r = self.client.post(reverse("bank:customer"), {
            "action": "signup", "name": "New Person", "email": "new@test.example", "phone": "01700000000",
            "address": "Road", "account_type": "Savings", "password1": PASSWORD, "password2": PASSWORD},
            follow=True)
        new = Customer.objects.get(user__username="new@test.example")
        self.assertContains(r, f"Your account number is {new.account}")   # bug 11

    def test_pages_need_the_right_sign_in(self):
        r = self.client.get(reverse("bank:customer_dashboard"))
        self.assertRedirects(r, reverse("bank:customer"))
        self.sign_in(self.c)
        r = self.client.get(reverse("bank:admin_dashboard"))
        self.assertRedirects(r, reverse("bank:admin"))                   # bug 12
        r = self.client.post(reverse("bank:delete_customer", args=[self.other.pk]))
        self.assertTrue(Customer.objects.filter(pk=self.other.pk).exists())

    def test_customer_tabs_and_actions(self):
        self.sign_in(self.c)
        for tab in ["deposit", "withdraw", "transfer", "loan", "payloan"]:
            r = self.client.get(reverse("bank:customer_dashboard") + f"?tab={tab}")
            self.assertEqual(r.status_code, 200, tab)
            self.assertContains(r, 'aria-current="page"')
        url = reverse("bank:customer_dashboard")
        r = self.client.post(url, {"action": "deposit", "amount": "1,500"}, follow=True)
        self.assertContains(r, "1,500 Tk deposited")
        self.assertContains(r, "6,500 Tk")
        r = self.client.post(url, {"action": "withdraw", "amount": "abc"})
        self.assertContains(r, "Enter the amount as a number")             # bug 1: no crash
        r = self.client.post(url, {"action": "withdraw", "amount": "99999"})
        self.assertContains(r, "You can withdraw up to 6,500 Tk")
        r = self.client.post(url, {"action": "loan", "amount": "2000"}, follow=True)
        self.assertContains(r, "Loan approved")
        r = self.client.post(url, {"action": "payloan", "source": "balance", "amount": "500"}, follow=True)
        self.assertContains(r, "You still owe 1,500 Tk")
        r = self.client.get(url + "?show=loan")
        self.assertContains(r, "+2,000 Tk")
        self.assertNotContains(r, "+1,500 Tk")

    def test_transfer_shows_the_receiver_before_sending(self):
        self.sign_in(self.c)
        url = reverse("bank:customer_dashboard")
        r = self.client.post(url, {"action": "transfer", "account": self.other.account, "amount": "1000"})
        self.assertContains(r, f"Send 1,000 Tk to {self.other.name}?")
        self.assertEqual(snap(self.other)["balance"], 0)          # nothing sent yet
        r = self.client.post(url, {"action": "transfer", "account": self.other.account, "amount": "1000",
                                   "confirmed": "yes"}, follow=True)
        self.assertContains(r, "1,000 Tk sent to")
        self.assertEqual(snap(self.other)["balance"], 1000)
        r = self.client.post(url, {"action": "transfer", "account": self.c.account, "amount": "10"})
        self.assertContains(r, "your own account")

    def test_admin_panel_tabs_and_actions(self):
        self.sign_in(self.admin)
        url = reverse("bank:admin_dashboard")
        for tab in ["customers", "open", "loans", "switches", "admins"]:
            self.assertEqual(self.client.get(url + f"?tab={tab}").status_code, 200, tab)
        r = self.client.get(url + "?tab=customers&q=" + self.other.account[:6])
        self.assertContains(r, self.other.name)
        self.assertContains(r, "5,000 Tk")                         # total balance
        r = self.client.post(url, {"action": "open", "name": "Opened By Admin", "email": "opened@test.example",
                                   "phone": "01700000000", "address": "Road", "account_type": "Current",
                                   "password1": PASSWORD, "password2": PASSWORD}, follow=True)
        self.assertContains(r, "Account opened for Opened By Admin")
        self.client.post(url, {"action": "bank_withdraw"})
        self.assertFalse(Bank.get().withdraw_permission)
        self.client.post(url, {"action": "bank_loan"})
        self.assertFalse(Bank.get().loan_permission)
        self.client.post(url, {"action": "customer_loan", "customer": self.c.pk})
        self.c.refresh_from_db()
        self.assertFalse(self.c.loan_permission)
        r = self.client.post(url, {"action": "add_admin", "name": "Second Admin", "email": "admin2@test.example",
                                   "phone": "01700000000", "address": "Road",
                                   "password1": PASSWORD, "password2": PASSWORD}, follow=True)
        self.assertContains(r, "Second Admin is now an admin")

    def test_customer_sees_the_bank_switches(self):
        Bank.objects.filter(pk=1).update(withdraw_permission=False, loan_permission=False)
        self.sign_in(self.c)
        r = self.client.get(reverse("bank:customer_dashboard"))
        self.assertContains(r, "paused withdrawals")
        self.assertContains(r, "stopped giving loans")

    def test_delete_asks_first_and_warns(self):
        self.sign_in(self.admin)
        url = reverse("bank:delete_customer", args=[self.c.pk])
        r = self.client.get(url)
        self.assertContains(r, "still holds 5,000 Tk")             # bug 23
        self.assertTrue(Customer.objects.filter(pk=self.c.pk).exists())
        self.client.post(url)
        self.assertFalse(Customer.objects.filter(pk=self.c.pk).exists())
        self.assertFalse(User.objects.filter(username="cp@test.example").exists())

    def test_first_admin_page_only_when_there_is_no_admin(self):
        r = self.client.get(reverse("bank:first_admin"))
        self.assertRedirects(r, reverse("bank:admin"))
        BankAdmin.objects.all().delete()
        r = self.client.post(reverse("bank:first_admin"), {
            "name": "First Admin", "email": "first@test.example", "phone": "01700000000", "address": "Road",
            "password1": PASSWORD, "password2": PASSWORD})
        self.assertRedirects(r, reverse("bank:admin_dashboard"))

    def test_sign_out_needs_post_and_csrf_is_checked(self):
        self.sign_in(self.c)
        self.assertEqual(self.client.get(reverse("bank:sign_out")).status_code, 405)
        strict = Client(enforce_csrf_checks=True)
        strict.force_login(self.c.user)
        r = strict.post(reverse("bank:customer_dashboard"), {"action": "deposit", "amount": "100"})
        self.assertEqual(r.status_code, 403)                       # no CSRF token, refused
        self.client.post(reverse("bank:sign_out"))
        self.assertRedirects(self.client.get(reverse("bank:customer_dashboard")), reverse("bank:customer"))

    def test_signed_in_users_skip_the_sign_in_pages(self):
        self.sign_in(self.c)
        self.assertRedirects(self.client.get(reverse("bank:customer") + "?tab=signup"),
                             reverse("bank:customer_dashboard"))
        self.sign_in(self.admin)
        self.assertRedirects(self.client.get(reverse("bank:admin")), reverse("bank:admin_dashboard"))

    def test_any_signed_in_user_can_sign_out(self):
        su = User.objects.create_superuser("root", "root@test.example", PASSWORD)
        self.client.force_login(su)
        self.assertContains(self.client.get(reverse("bank:home")), "Sign out")

    def test_names_that_look_like_html_are_shown_as_text(self):
        Customer.objects.filter(pk=self.c.pk).update(name="<script>alert(1)</script>")
        self.sign_in(self.admin)
        r = self.client.get(reverse("bank:admin_dashboard"))
        self.assertNotContains(r, "<script>alert(1)</script>")
        self.assertContains(r, "&lt;script&gt;")


class SeedCommand(TestCase):
    def test_seed_reset_and_empty(self):
        out = StringIO()
        call_command("seed_demo", stdout=out)
        self.assertIn("Demo bank ready", out.getvalue())
        arif = Customer.objects.get(user__username="arif@example.com")
        self.assertEqual((arif.balance, arif.loan, arif.loan_count), (33000, 7000, 1))
        self.assertEqual(Customer.objects.count(), 5)
        self.assertEqual(Bank.get().total_balance(), 33000 + 14000 + 46500 + 6500)
        self.assertTrue(services.sign_in("admin", "admin@example.com", "admin123")[0])
        with self.assertRaises(Exception):
            call_command("seed_demo", stdout=StringIO())          # already there
        make_customer("extra", 100)
        call_command("seed_demo", "--reset", "--yes", stdout=StringIO())
        self.assertEqual(Customer.objects.count(), 5)
        call_command("seed_demo", "--empty", "--yes", stdout=StringIO())
        self.assertEqual((Customer.objects.count(), BankAdmin.objects.count(), Transaction.objects.count()), (0, 0, 0))

    def test_tk_format(self):
        self.assertEqual(tk(0), "0 Tk")
        self.assertEqual(tk(1500), "1,500 Tk")
        self.assertEqual(tk(10000000), "1,00,00,000 Tk")
