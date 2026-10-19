from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def valor_financiero(valor):
    return f"Q{valor:,.2f}" if isinstance(valor, Decimal) else valor
