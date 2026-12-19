"""
Forms: they read what was typed, check it, and give clean values to the views.

In the Python program this was int(input(...)) inside while loops in main.py.
A typo there crashed the program (bug 1); here a bad value just shows a message
under the box.
"""

import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password

from .models import MAX_AMOUNT, Customer, tk

User = get_user_model()


def normalise_email(value):
    """'  Arif@Example.COM ' -> 'arif@example.com' (bug 16: sign-in needed it typed exactly)."""
    return (value or "").strip().lower()


# ----- Small reusable fields -------------------------------------------------------

class AmountField(forms.CharField):
    """Whole Taka, commas and spaces allowed: '1,500' -> 1500."""

    def __init__(self, **kwargs):
        kwargs.setdefault("label", "Amount (Tk)")
        kwargs.setdefault("max_length", 14)
        kwargs.setdefault("widget", forms.TextInput(attrs={
            "inputmode": "numeric", "autocomplete": "off", "placeholder": "e.g. 1500"}))
        super().__init__(**kwargs)
        self.error_messages["required"] = "Enter an amount."

    def clean(self, value):
        text = re.sub(r"[,\s]", "", super().clean(value))
        if re.fullmatch(r"[0-9]+\.[0-9]+", text):
            raise forms.ValidationError("Use whole Taka only, like 1500.")
        if not re.fullmatch(r"[0-9]+", text):   # ASCII digits only
            raise forms.ValidationError("Enter the amount as a number, like 1500.")
        amount = int(text)
        if amount <= 0:
            raise forms.ValidationError("The amount must be more than 0.")   # Python: "Invalid Amount"
        if amount > MAX_AMOUNT:
            raise forms.ValidationError(f"The most for one transaction is {tk(MAX_AMOUNT)}.")
        return amount


class AccountNumberField(forms.CharField):
    """10 digits, kept as text so a leading 0 is never lost (bug 9)."""

    def __init__(self, **kwargs):
        kwargs.setdefault("label", "Receiver's account number")
        kwargs.setdefault("max_length", 14)
        kwargs.setdefault("widget", forms.TextInput(attrs={
            "inputmode": "numeric", "autocomplete": "off", "placeholder": "10 digits"}))
        super().__init__(**kwargs)
        self.error_messages["required"] = "Enter the receiver's account number."

    def clean(self, value):
        text = re.sub(r"[\s-]", "", super().clean(value))
        if not re.fullmatch(r"[0-9]{10}", text):
            raise forms.ValidationError("An account number has 10 digits.")
        return text


# ----- Sign in ---------------------------------------------------------------------

class SignInForm(forms.Form):
    email = forms.CharField(label="Email", max_length=100,
                            widget=forms.EmailInput(attrs={"autocomplete": "username", "autofocus": True}))
    password = forms.CharField(label="Password", max_length=128, strip=False,
                               widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    def clean_email(self):
        return normalise_email(self.cleaned_data["email"])


# ----- Opening accounts (customers and admins) --------------------------------------

class PersonForm(forms.Form):
    """The details every person has (Python: class user's __init__), plus a password
    typed twice. Python looped forever on a mismatch and accepted an empty password
    (bug 14), never checked the email or phone (bug 15) and let one email open many
    accounts (bug 8)."""

    name = forms.CharField(label="Full name", max_length=60)
    email = forms.CharField(label="Email", max_length=100, widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    phone = forms.CharField(label="Phone", max_length=20, widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}))
    address = forms.CharField(label="Address", max_length=120)
    password1 = forms.CharField(label="Password", strip=False, max_length=128,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                                help_text="At least 8 characters, not only numbers, and not a common password.")
    password2 = forms.CharField(label="Type the password again", strip=False, max_length=128,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())

    def clean_address(self):
        return " ".join(self.cleaned_data["address"].split())

    def clean_email(self):
        email = normalise_email(self.cleaned_data["email"])
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
            raise forms.ValidationError("Enter a full email address, like name@example.com.")
        if User.objects.filter(username=email).exists():
            raise forms.ValidationError("This email already has an account. Sign in instead, or use another email.")
        return email

    def clean_phone(self):
        phone = " ".join(self.cleaned_data["phone"].split())
        if not re.fullmatch(r"\+?[0-9 -]+", phone):
            raise forms.ValidationError("Use digits only, with an optional + at the start.")
        digits = len(re.sub(r"[^0-9]", "", phone))
        if digits < 6 or digits > 15:
            raise forms.ValidationError("A phone number has 6 to 15 digits.")
        return phone

    def clean(self):
        data = super().clean()
        p1, p2 = data.get("password1"), data.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords are different. Type the same one twice.")
        elif p1:
            # Django's own password rules (settings.AUTH_PASSWORD_VALIDATORS).
            temp_user = User(username=data.get("email") or "", email=data.get("email") or "",
                             first_name=data.get("name") or "")
            try:
                validate_password(p1, temp_user)
            except forms.ValidationError as e:
                self.add_error("password1", e)
        return data


class CustomerForm(PersonForm):
    """Python: add_customer / create_user_account (asked for the account type too)."""

    account_type = forms.ChoiceField(label="Account type", choices=Customer.ACCOUNT_TYPES,
                                     initial=Customer.SAVINGS, widget=forms.RadioSelect)
    field_order = ["name", "email", "phone", "address", "account_type", "password1", "password2"]


class AdminForm(PersonForm):
    """Python: add_admin. Here only for the very first admin, or by another admin (bug 12)."""


# ----- Customer actions ------------------------------------------------------------

class AmountForm(forms.Form):
    """Deposit, withdraw and take a loan: only an amount."""
    amount = AmountField()


class TransferForm(forms.Form):
    account = AccountNumberField()
    amount = AmountField()


class PayLoanForm(forms.Form):
    source = forms.ChoiceField(
        label="Pay with",
        choices=[(Customer.CASH, "Cash at the counter"), (Customer.FROM_BALANCE, "Money in my account")],
        initial=Customer.CASH, widget=forms.RadioSelect)
    amount = AmountField()
    field_order = ["source", "amount"]
