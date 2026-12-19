"""
AB Bank database tables (Django models).

Each class with a table becomes a table in MySQL when you run `migrate`.
They match the classes in the original Python program:

    Bank.py         class Bank         -> class Bank         (one row: the name and the two switches)
    user.py         class user(ABC)    -> class Person       (abstract: no table of its own)
    user.py         class Customer     -> class Customer
    user.py         class Admin        -> class BankAdmin    ("Admin" is easy to mix up with Django's own admin site)
    transaction.py  class Transaction  -> class Transaction

Email and password live in Django's built-in User table (django.contrib.auth),
which stores only a salted hash of the password. Customer and BankAdmin each
point to one User with a OneToOneField.

The money methods (deposit, withdraw, ...) return a Result instead of
print()-ing, and the views show its message on the page.
"""

import secrets
from collections import namedtuple

from django.conf import settings
from django.db import models
from django.db import transaction as db_transaction
from django.utils import timezone

# ----- The bank's rules (numbers from the original program) ----------------------

LOANS_PER_CYCLE = 2        # Python: self.loan_count = 2
LOAN_MULTIPLIER = 2        # Python: refused when amount > self.balance * 2
MAX_AMOUNT = 10_000_000    # 1 crore Taka per transaction (Python had no limit)

# What every money method gives back: ok is True or False, message is for the page.
Result = namedtuple("Result", "ok message")


def tk(n):
    """1234567 -> '12,34,567 Tk' (Bangladeshi grouping, like the JS version)."""
    n = int(n)
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if n < 0 else "") + s + " Tk"


def check_amount(amount):
    """Last safety check on an amount. The forms check it first with friendlier
    messages; this is here so calling a method directly can't skip it (bug 5)."""
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        return "The amount must be a whole number more than 0."
    if amount > MAX_AMOUNT:
        return f"The most for one transaction is {tk(MAX_AMOUNT)}."
    return None


# ----- Bank ---------------------------------------------------------------------

class Bank(models.Model):
    """Python: class Bank. There is only ever one row (id 1)."""

    name = models.CharField(max_length=40, default="AB")
    loan_permission = models.BooleanField(default=True)      # Python: loan_permision
    withdraw_permission = models.BooleanField(default=True)  # Python: withdraw_permision

    class Meta:
        db_table = "bank"

    def __str__(self):
        return f"{self.name} Bank"

    @classmethod
    def get(cls):
        """The bank's one row (made the first time it's needed)."""
        bank, _ = cls.objects.get_or_create(pk=1, defaults={"name": settings.BANK_NAME})
        return bank

    # Python: check_balance()
    def total_balance(self):
        return Customer.objects.aggregate(total=models.Sum("balance"))["total"] or 0

    # Python: loan_balance()
    def total_loan(self):
        return Customer.objects.aggregate(total=models.Sum("loan"))["total"] or 0


# ----- People -------------------------------------------------------------------

class Person(models.Model):
    """Python: class user(ABC). The shared details. 'abstract = True' means Django
    makes no table for Person; Customer and BankAdmin each get these columns."""

    name = models.CharField(max_length=60)
    phone = models.CharField(max_length=20)
    address = models.CharField(max_length=120)
    created = models.DateTimeField(default=timezone.now)

    class Meta:
        abstract = True

    @property
    def email(self):
        return self.user.email

    def __str__(self):
        return self.name


def new_account_number():
    """10 digits as text, never starting with 0, and not used yet.
    (Python made it an int, so about 1 in 10 lost its leading 0 (bug 9), and it
    never checked whether the number was already taken (bug 10).)"""
    while True:
        number = str(secrets.randbelow(9) + 1) + "".join(str(secrets.randbelow(10)) for _ in range(9))
        if not Customer.objects.filter(account=number).exists():
            return number


class Customer(Person):
    """Python: class Customer(user)."""

    SAVINGS = "Savings"
    CURRENT = "Current"   # Python stored the typo "Cuurent" (bug 18)
    ACCOUNT_TYPES = [(SAVINGS, "Savings"), (CURRENT, "Current")]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="customer")
    account = models.CharField(max_length=10, unique=True, default=new_account_number)
    account_type = models.CharField(max_length=10, choices=ACCOUNT_TYPES, default=SAVINGS)
    balance = models.PositiveBigIntegerField(default=0)
    loan = models.PositiveBigIntegerField(default=0)                          # loan still owed
    loan_count = models.PositiveSmallIntegerField(default=LOANS_PER_CYCLE)    # loans left
    loan_permission = models.BooleanField(default=True)

    class Meta:
        db_table = "customer"
        ordering = ["name", "id"]

    # --- helpers ---

    def _locked(self):
        """This customer's row, read again and locked until the database
        transaction ends, so two requests can't change one balance at once."""
        return Customer.objects.select_for_update().get(pk=self.pk)

    def _record(self, kind, amount, other_account=""):
        Transaction.objects.create(customer=self, kind=kind, amount=amount,
                                   other_account=other_account, balance_after=self.balance)

    def _done(self, fresh, message):
        """Copy the saved values back onto this object, so the caller sees them."""
        self.balance, self.loan, self.loan_count = fresh.balance, fresh.loan, fresh.loan_count
        return Result(True, message)

    # --- Python: deposit(amount) ---

    def deposit(self, amount):
        error = check_amount(amount)
        if error:
            return Result(False, error)
        with db_transaction.atomic():
            me = self._locked()
            me.balance += amount
            me.save(update_fields=["balance"])
            me._record(Transaction.DEPOSIT, amount)
        return self._done(me, f"{tk(amount)} deposited. Your balance is now {tk(me.balance)}.")

    # --- Python: withdraw(amount) ---

    def withdraw(self, amount):
        bank = Bank.get()
        if not bank.withdraw_permission:   # was only checked in main.py, and said "BANKRUPT" (bugs 5, 22)
            return Result(False, f"{bank.name} Bank has paused withdrawals for now. Please contact the bank.")
        error = check_amount(amount)
        if error:
            return Result(False, error)
        with db_transaction.atomic():
            me = self._locked()
            # Python printed "has 0 balance" AND "Withdrawal amount exceeded" here (bug 6).
            if me.balance == 0:
                return Result(False, "Your balance is 0, so there is nothing to withdraw.")
            if amount > me.balance:
                return Result(False, f"You can withdraw up to {tk(me.balance)}.")
            me.balance -= amount
            me.save(update_fields=["balance"])
            me._record(Transaction.WITHDRAW, amount)
        return self._done(me, f"{tk(amount)} withdrawn. Your balance is now {tk(me.balance)}.")

    # --- Python: transfer_balance(amount, account, bank) ---

    def transfer(self, amount, account):
        account = str(account).replace(" ", "").replace("-", "")
        if not (len(account) == 10 and account.isascii() and account.isdigit()):
            return Result(False, "An account number has 10 digits.")
        if account == self.account:        # was only checked in main.py (bug 5)
            return Result(False, "You can't send money to your own account.")
        error = check_amount(amount)
        if error:
            return Result(False, error)
        with db_transaction.atomic():
            # Lock both rows, always in account-number order, so two opposite
            # transfers at the same moment can't wait on each other forever.
            rows = {c.account: c for c in Customer.objects.select_for_update()
                    .filter(account__in=[self.account, account]).order_by("account")}
            me, receiver = rows.get(self.account), rows.get(account)
            if me is None:
                return Result(False, "Your account was not found.")
            if receiver is None:
                return Result(False, "No account has that number. Check it and try again.")
            if me.balance == 0:
                return Result(False, "Your balance is 0, so there is nothing to send.")
            if amount > me.balance:
                return Result(False, f"You can send up to {tk(me.balance)}.")
            me.balance -= amount
            receiver.balance += amount
            me.save(update_fields=["balance"])
            receiver.save(update_fields=["balance"])
            me._record(Transaction.TRANSFER_OUT, amount, receiver.account)
            receiver._record(Transaction.TRANSFER_IN, amount, me.account)
        return self._done(me, f"{tk(amount)} sent to {receiver.name} ({receiver.account}). "
                              f"Your balance is now {tk(me.balance)}.")

    # --- loans ---

    def max_loan(self):
        """Most you can borrow right now (bug 3).
        Python allowed a new loan up to 2 x balance, but the balance already held
        borrowed money, so loans grew on top of loans. Here:
            own money = balance - loan still owed
            all loans together may be up to 2 x own money
        For a first loan this is exactly the old rule."""
        own = max(0, self.balance - self.loan)
        return max(0, LOAN_MULTIPLIER * own - self.loan)

    def loan_block_reason(self):
        """Why this customer can't borrow right now, or None if they can."""
        bank = Bank.get()
        if not bank.loan_permission:
            return f"{bank.name} Bank has stopped giving loans for now."
        if not self.loan_permission:
            return "Loans are turned off for your account. Please contact the bank."
        if self.loan_count <= 0:
            return f"You have used both loans. Pay back the {tk(self.loan)} you owe to borrow again."
        if self.max_loan() == 0:
            return ("You can borrow up to twice your own money in the account "
                    "(your balance minus what you owe). Deposit some money first.")
        return None

    # Python: take_loan(amount)
    def take_loan(self, amount):
        error = check_amount(amount)
        if error:
            return Result(False, error)
        with db_transaction.atomic():
            me = self._locked()
            # Python printed "Rejected" when loans were off for you, then gave the loan anyway (bug 4).
            reason = me.loan_block_reason()
            if reason:
                return Result(False, reason)
            limit = me.max_loan()
            if amount > limit:
                return Result(False, f"You can borrow up to {tk(limit)} right now "
                                     "(twice your own money, minus what you already owe).")
            me.loan += amount
            me.balance += amount
            me.loan_count -= 1
            me.save(update_fields=["loan", "balance", "loan_count"])
            me._record(Transaction.LOAN, amount)
        return self._done(me, f"Loan approved: {tk(amount)} added to your balance. Loans left: {me.loan_count}.")

    # Python: pay_loan(amount)
    CASH, FROM_BALANCE = "cash", "balance"

    def pay_loan(self, amount, source=CASH):
        """source "cash" is the original: you pay at the counter, your balance stays
        the same, and anything over the loan is deposited.
        source "balance" is new: the payment comes out of your account."""
        if source not in (self.CASH, self.FROM_BALANCE):
            return Result(False, "Choose how you are paying.")
        error = check_amount(amount)
        if error:
            return Result(False, error)
        with db_transaction.atomic():
            me = self._locked()
            if me.loan == 0:               # was only checked in main.py (bug 5)
                return Result(False, "You don't owe any loan.")
            if source == self.FROM_BALANCE:
                if amount > me.loan:
                    return Result(False, f"You owe {tk(me.loan)}, so pay that much or less from your balance.")
                if amount > me.balance:
                    return Result(False, f"Your balance is {tk(me.balance)}, which is not enough.")
                me.balance -= amount
            owed = me.loan
            if amount >= owed:
                extra = amount - owed
                me.loan = 0
                me.loan_count = LOANS_PER_CYCLE
                me._record(Transaction.LOAN_PAYMENT, owed)
                if extra:
                    me.balance += extra
                    me._record(Transaction.DEPOSIT, extra)
                    message = (f"Loan paid off. The extra {tk(extra)} went into your account. "
                               f"Your balance is now {tk(me.balance)}.")
                else:
                    message = (f"Loan paid off. You can take up to {LOANS_PER_CYCLE} loans again. "
                               f"Your balance is {tk(me.balance)}.")
            else:
                me.loan -= amount
                me._record(Transaction.LOAN_PAYMENT, amount)
                message = f"{tk(amount)} paid. You still owe {tk(me.loan)}. Your balance is {tk(me.balance)}."
            me.save(update_fields=["loan", "balance", "loan_count"])
        return self._done(me, message)

    # Python: check_transaction(bank) printed six lists; here one list, newest first.
    def history(self, kind=None):
        rows = self.transactions.all()
        if kind:
            rows = rows.filter(kind=kind)
        return rows


class BankAdmin(Person):
    """Python: class Admin(user). The old admin menu items are views in views.py."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bank_admin")

    class Meta:
        db_table = "bank_admin"
        ordering = ["created", "id"]


# ----- Transaction --------------------------------------------------------------

class Transaction(models.Model):
    """Python: class Transaction(account, amount, date, transfer).
    Python kept six lists per customer; here it's one table with a 'kind' column,
    so the order of everything is kept and the page can filter by kind."""

    DEPOSIT = "deposit"            # Python list: deposit_transaction
    WITHDRAW = "withdraw"          # withdraw_transaction
    TRANSFER_OUT = "transfer_out"  # transfer_transaction
    TRANSFER_IN = "transfer_in"    # recevied_transaction
    LOAN = "loan"                  # loan_transaction
    LOAN_PAYMENT = "loan_payment"  # loan_pay_transaction
    KINDS = [
        (DEPOSIT, "Deposit"), (WITHDRAW, "Withdrawal"), (TRANSFER_OUT, "Transfer sent"),
        (TRANSFER_IN, "Transfer received"), (LOAN, "Loan"), (LOAN_PAYMENT, "Loan payment"),
    ]
    MONEY_IN = {DEPOSIT, TRANSFER_IN, LOAN}

    customer = models.ForeignKey(Customer, on_delete=models.CASCADE, related_name="transactions")
    kind = models.CharField(max_length=12, choices=KINDS)
    amount = models.PositiveBigIntegerField()
    other_account = models.CharField(max_length=10, blank=True)   # Python: transfer (0 when none)
    balance_after = models.PositiveBigIntegerField()
    date = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "bank_transaction"
        ordering = ["-date", "-id"]   # newest first

    def __str__(self):
        return f"{self.get_kind_display()} {self.amount} ({self.customer.account})"

    @property
    def is_money_in(self):
        return self.kind in self.MONEY_IN
