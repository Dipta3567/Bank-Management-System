"""
Opening accounts and signing in. Used by the views and by the seed_demo command.

Python: Bank.add_customer, Bank.add_admin, Bank.login_user, Bank.login_admin,
Bank.find_user and Admin.delete_user_account.
"""

import time

from django.contrib.auth import authenticate, get_user_model
from django.core.cache import cache
from django.db import transaction as db_transaction

from .models import BankAdmin, Customer

User = get_user_model()

MAX_TRIES = 3       # wrong passwords before the form waits (bug 17: Python had no limit)
LOCK_SECONDS = 30


def _new_user(email, name, password):
    """Django's User row. The username is the email in lower case, so an email can
    only be used once (bug 8). set_password() keeps only a salted hash (bug 13)."""
    user = User(username=email, email=email, first_name=name[:150])
    user.set_password(password)
    user.save()
    return user


@db_transaction.atomic
def open_customer(name, email, phone, address, account_type, password):
    """Python: Bank.add_customer(...). Returns the new Customer, with its account number."""
    user = _new_user(email, name, password)
    return Customer.objects.create(user=user, name=name, phone=phone, address=address,
                                   account_type=account_type)


@db_transaction.atomic
def create_bank_admin(name, email, phone, address, password):
    """Python: Bank.add_admin(...)."""
    user = _new_user(email, name, password)
    return BankAdmin.objects.create(user=user, name=name, phone=phone, address=address)


def find_customer(account):
    """Python: Bank.find_user(account). None when there's no such account
    (Python printed "There is no user" in the middle of other things, bug 7)."""
    return Customer.objects.filter(account=account).select_related("user").first()


@db_transaction.atomic
def delete_customer(customer):
    """Python: Admin.delete_user_account(bank, account). Deleting the User row also
    deletes the Customer row and its transactions (on_delete=CASCADE). Other
    customers' history keeps the old account number on past transfers."""
    customer.user.delete()


# ----- Signing in, with a short wait after 3 wrong tries --------------------------

def _key(role, email):
    return f"ab-signin:{role}:{email}"


def sign_in(role, email, password):
    """role is "customer" or "admin".
    Returns (person, error). person is the Customer or BankAdmin when it worked."""
    key = _key(role, email)
    state = cache.get(key) or {"tries": 0, "locked_until": 0}
    now = time.time()
    if state["locked_until"] > now:
        wait = int(state["locked_until"] - now + 0.999)
        return None, f"Too many wrong tries. Please wait {wait} seconds and try again."
    if state["locked_until"]:
        state = {"tries": 0, "locked_until": 0}

    user = authenticate(username=email, password=password) if email and password else None
    person = None
    if user is not None:
        # The right password, but it has to be the right kind of account for this panel.
        person = getattr(user, "customer", None) if role == "customer" else getattr(user, "bank_admin", None)
    if person is not None:
        cache.delete(key)
        return person, None

    state["tries"] += 1
    if state["tries"] >= MAX_TRIES:
        state["locked_until"] = now + LOCK_SECONDS
        cache.set(key, state, LOCK_SECONDS + 5)
        return None, f"Too many wrong tries. Please wait {LOCK_SECONDS} seconds and try again."
    cache.set(key, state, 15 * 60)
    left = MAX_TRIES - state["tries"]
    panel = "a customer" if role == "customer" else "an admin"
    return None, (f"Wrong email or password for {panel} account. "
                  f"{left} {'try' if left == 1 else 'tries'} left before a short wait.")
