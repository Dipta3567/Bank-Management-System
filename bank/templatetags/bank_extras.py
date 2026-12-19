"""Small helpers for templates: {% load bank_extras %} then {{ amount|tk }}."""

from django import template

from ..models import tk as format_tk

register = template.Library()


@register.filter
def tk(value):
    """{{ 1234567|tk }} -> 12,34,567 Tk"""
    try:
        return format_tk(value)
    except (TypeError, ValueError):
        return value
