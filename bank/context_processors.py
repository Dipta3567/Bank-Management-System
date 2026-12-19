"""Values every page (template) can use, like the bank's name and who is signed in."""

from .models import Bank


def bank_context(request):
    user = getattr(request, "user", None)
    me_customer = me_admin = None
    if user is not None and user.is_authenticated:
        me_customer = getattr(user, "customer", None)
        me_admin = getattr(user, "bank_admin", None)
    return {
        "bank": Bank.get(),
        "me_customer": me_customer,
        "me_admin": me_admin,
    }
