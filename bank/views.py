"""
Views: one Python function per page. Each gets the browser's request and
returns a page (render) or sends the browser somewhere else (redirect).

They replace the menus in main.py:

    main menu (1 Admin, 2 Customer, 3 Exit)  -> home, customer_entry, admin_entry, sign_out
    user_system() menu                       -> customer_dashboard (+ transfer confirm)
    admin_system() menu                      -> admin_dashboard (+ delete_customer)

The banking rules are NOT here; they're in models.py, so every page uses the same ones.
"""

from functools import wraps

from django.contrib import messages
from django.contrib.auth import login, logout
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import services
from .forms import AdminForm, AmountForm, CustomerForm, PayLoanForm, SignInForm, TransferForm
from .models import LOAN_MULTIPLIER, LOANS_PER_CYCLE, MAX_AMOUNT, Bank, BankAdmin, Customer, Transaction, tk

DEMO = {
    "admin_email": "admin@example.com",
    "admin_password": "admin123",
    "customer_emails": ["arif@example.com", "farhana@example.com", "tanvir@example.com",
                        "sadia@example.com", "rakib@example.com"],
    "customer_password": "demo1234",
}


# ----- Who may open which page --------------------------------------------------

def customer_required(view):
    """Only a signed-in customer may open this page."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        customer = getattr(request.user, "customer", None) if request.user.is_authenticated else None
        if customer is None:
            messages.info(request, "Please sign in as a customer first.")
            return redirect("bank:customer")
        return view(request, customer, *args, **kwargs)
    return wrapper


def bank_admin_required(view):
    """Only a signed-in bank admin may open this page (bug 12)."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        admin = getattr(request.user, "bank_admin", None) if request.user.is_authenticated else None
        if admin is None:
            messages.info(request, "Please sign in as an admin first.")
            return redirect("bank:admin")
        return view(request, admin, *args, **kwargs)
    return wrapper


def _with_tab(name, tab, **extra):
    """URL of a page with ?tab=... (and anything else) on the end."""
    from urllib.parse import urlencode
    params = {"tab": tab, **{k: v for k, v in extra.items() if v}}
    return reverse(name) + "?" + urlencode(params)


# ----- Home: the old main menu ------------------------------------------------------

def home(request):
    if request.user.is_authenticated:
        if hasattr(request.user, "customer"):
            return redirect("bank:customer_dashboard")
        if hasattr(request.user, "bank_admin"):
            return redirect("bank:admin_dashboard")
    return render(request, "bank/home.html", {
        "needs_first_admin": not BankAdmin.objects.exists(),
        "demo": DEMO,
        "demo_ready": Customer.objects.filter(user__username__in=DEMO["customer_emails"]).exists(),
    })


def first_admin(request):
    """The very first admin. Only works while the bank has no admin at all.
    (Python let anyone make themselves an admin from the main menu, bug 12.)"""
    if BankAdmin.objects.exists():
        messages.info(request, "The bank already has an admin. New admins are added from the admin panel.")
        return redirect("bank:admin")
    form = AdminForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        admin = services.create_bank_admin(d["name"], d["email"], d["phone"], d["address"], d["password1"])
        login(request, admin.user)
        messages.success(request, f"Welcome, {admin.name}. You are the bank's first admin.")
        return redirect("bank:admin_dashboard")
    return render(request, "bank/first_admin.html", {"form": form})


def _sign_in_page(request, role):
    """Shared by the customer and admin panels: sign in (and, for customers, sign up)."""
    # Already signed in to this panel: go to its dashboard, so a signed-in
    # customer can't open a second account here and swap sessions by accident.
    if request.user.is_authenticated:
        if role == "customer" and hasattr(request.user, "customer"):
            return redirect("bank:customer_dashboard")
        if role == "admin" and hasattr(request.user, "bank_admin"):
            return redirect("bank:admin_dashboard")
    tab = request.GET.get("tab", "signin")
    signin_form = SignInForm()
    signup_form = CustomerForm() if role == "customer" else None

    if request.method == "POST":
        if request.POST.get("action") == "signup" and role == "customer":
            tab = "signup"
            signup_form = CustomerForm(request.POST)
            if signup_form.is_valid():
                d = signup_form.cleaned_data
                customer = services.open_customer(d["name"], d["email"], d["phone"], d["address"],
                                                  d["account_type"], d["password1"])
                login(request, customer.user)
                # Python never told new customers their account number (bug 11).
                messages.success(request, f"Your account is open. Your account number is {customer.account}.")
                return redirect("bank:customer_dashboard")
        else:
            tab = "signin"
            signin_form = SignInForm(request.POST)
            if signin_form.is_valid():
                person, error = services.sign_in(role, signin_form.cleaned_data["email"],
                                                 signin_form.cleaned_data["password"])
                if person:
                    login(request, person.user)
                    messages.success(request, f"Welcome back, {person.name}.")
                    return redirect("bank:customer_dashboard" if role == "customer" else "bank:admin_dashboard")
                signin_form.add_error(None, error)

    return render(request, "bank/sign_in.html", {
        "role": role, "tab": tab, "signin_form": signin_form, "signup_form": signup_form,
        "needs_first_admin": not BankAdmin.objects.exists(),
    })


def customer_entry(request):
    return _sign_in_page(request, "customer")


def admin_entry(request):
    return _sign_in_page(request, "admin")


@require_POST
def sign_out(request):
    """The old 'Exit' option."""
    logout(request)
    messages.info(request, "You are signed out.")
    return redirect("bank:home")


# ----- Customer: the old user_system() menu ----------------------------------------

CUSTOMER_TABS = [
    ("deposit", "Deposit"), ("withdraw", "Withdraw"), ("transfer", "Transfer"),
    ("loan", "Take a loan"), ("payloan", "Pay a loan"),
]


def _customer_form(tab, data=None):
    if tab == "transfer":
        return TransferForm(data)
    if tab == "payloan":
        return PayLoanForm(data)
    return AmountForm(data)


@customer_required
def customer_dashboard(request, customer):
    tab = request.POST.get("action") if request.method == "POST" else request.GET.get("tab")
    if tab not in dict(CUSTOMER_TABS):
        tab = "deposit"
    form = _customer_form(tab, request.POST if request.method == "POST" else None)

    if request.method == "POST" and form.is_valid():
        amount = form.cleaned_data["amount"]
        if tab == "transfer":
            account = form.cleaned_data["account"]
            receiver = services.find_customer(account)
            if request.POST.get("confirmed") != "yes" and receiver is not None and receiver != customer:
                # Show who the money goes to before sending it.
                return render(request, "bank/transfer_confirm.html", {
                    "customer": customer, "receiver": receiver, "amount": amount, "account": account,
                    "after": customer.balance - amount})
            result = customer.transfer(amount, account)
        elif tab == "deposit":
            result = customer.deposit(amount)
        elif tab == "withdraw":
            result = customer.withdraw(amount)
        elif tab == "loan":
            result = customer.take_loan(amount)
        else:
            result = customer.pay_loan(amount, form.cleaned_data["source"])

        if result.ok:
            # Post/Redirect/Get: refreshing the page afterwards won't do it twice.
            messages.success(request, result.message)
            return redirect(_with_tab("bank:customer_dashboard", tab))
        form.add_error(None, result.message)

    show = request.GET.get("show", "")
    if show not in dict(Transaction.KINDS):
        show = ""
    bank = Bank.get()
    notices = []
    if not bank.withdraw_permission:
        notices.append(f"{bank.name} Bank has paused withdrawals for now. Deposits and transfers still work.")
    if not bank.loan_permission:
        notices.append(f"{bank.name} Bank has stopped giving loans for now. You can still pay back a loan.")
    elif not customer.loan_permission:
        notices.append("Loans are turned off for your account. Please contact the bank.")

    return render(request, "bank/customer.html", {
        "customer": customer,
        "tabs": CUSTOMER_TABS,
        "tab": tab,
        "form": form,
        "notices": notices,
        "max_loan": customer.max_loan(),
        "loan_block": customer.loan_block_reason(),
        "history": customer.history(show or None),
        "kinds": Transaction.KINDS,
        "show": show,
        "rules": {"loans": LOANS_PER_CYCLE, "multiplier": LOAN_MULTIPLIER, "max": tk(MAX_AMOUNT)},
    })


# ----- Admin: the old admin_system() menu --------------------------------------------

ADMIN_TABS = [
    ("customers", "Customers"), ("open", "Open an account"), ("loans", "Loans"),
    ("switches", "Bank switches"), ("admins", "Admins"),
]


@bank_admin_required
def admin_dashboard(request, me):
    bank = Bank.get()
    tab = request.GET.get("tab", "customers")
    open_form = CustomerForm()
    admin_form = AdminForm()

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "open":                      # menu 1: Create User Account
            tab = "open"
            open_form = CustomerForm(request.POST)
            if open_form.is_valid():
                d = open_form.cleaned_data
                c = services.open_customer(d["name"], d["email"], d["phone"], d["address"],
                                           d["account_type"], d["password1"])
                messages.success(request, f"Account opened for {c.name}. The account number is {c.account}.")
                return redirect(_with_tab("bank:admin_dashboard", "customers"))

        elif action == "add_admin":               # new: admins add admins
            tab = "admins"
            admin_form = AdminForm(request.POST)
            if admin_form.is_valid():
                d = admin_form.cleaned_data
                a = services.create_bank_admin(d["name"], d["email"], d["phone"], d["address"], d["password1"])
                messages.success(request, f"{a.name} is now an admin.")
                return redirect(_with_tab("bank:admin_dashboard", "admins"))

        elif action in ("bank_loan", "bank_withdraw"):   # menu 6.1 and 7
            field = "loan_permission" if action == "bank_loan" else "withdraw_permission"
            setattr(bank, field, not getattr(bank, field))
            bank.save(update_fields=[field])
            what = "Loans" if action == "bank_loan" else "Withdrawals"
            messages.success(request, f"{what} for the whole bank are now {'on' if getattr(bank, field) else 'off'}.")
            return redirect(_with_tab("bank:admin_dashboard", "switches"))

        elif action == "customer_loan":           # menu 6.2: loan on/off for one customer
            pk = request.POST.get("customer", "")
            c = get_object_or_404(Customer, pk=int(pk) if pk.isdigit() else 0)
            c.loan_permission = not c.loan_permission
            c.save(update_fields=["loan_permission"])
            messages.success(request, f"Loans for {c.name} are now {'on' if c.loan_permission else 'off'}.")
            return redirect(_with_tab("bank:admin_dashboard", "customers", q=request.POST.get("q", "")))

    if tab not in dict(ADMIN_TABS):
        tab = "customers"

    q = request.GET.get("q", "").strip()
    customers = Customer.objects.select_related("user")
    if q:   # menu 3: User List, with a search box
        customers = customers.filter(Q(name__icontains=q) | Q(user__email__icontains=q) | Q(account__icontains=q))

    return render(request, "bank/admin_panel.html", {
        "me": me,
        "tabs": ADMIN_TABS,
        "tab": tab,
        "q": q,
        "customers": customers,
        "loan_customers": Customer.objects.filter(loan__gt=0),
        "customer_count": Customer.objects.count(),
        "total_balance": bank.total_balance(),   # menu 4: Check Total Balance
        "total_loan": bank.total_loan(),         # menu 5: Check Total Loan amount
        "admins": BankAdmin.objects.select_related("user"),
        "open_form": open_form,
        "admin_form": admin_form,
    })


@bank_admin_required
def delete_customer(request, me, pk):
    """Menu 2: Delete User Account. Asks first, and warns about money or a loan
    still in the account (bug 23)."""
    customer = get_object_or_404(Customer, pk=pk)
    if request.method == "POST":
        name, account = customer.name, customer.account
        services.delete_customer(customer)
        messages.success(request, f"The account of {name} ({account}) was deleted.")
        return redirect(_with_tab("bank:admin_dashboard", "customers"))
    return render(request, "bank/delete_confirm.html", {"customer": customer})
