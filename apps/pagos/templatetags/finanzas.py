from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def valor_financiero(valor):
    if isinstance(valor, Decimal):
        return f"Q{0 if valor == 0 else valor:,.2f}"
    return valor
