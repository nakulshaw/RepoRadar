"""Pricing rules for the sample shop."""

from .discounts import apply_discount


def calculate_total(subtotal: float, tax_rate: float) -> float:
    """Return the subtotal with tax applied."""
    discounted = apply_discount(subtotal, 0.1)
    return apply_tax(discounted, tax_rate)


def apply_tax(amount: float, rate: float) -> float:
    return amount * (1 + rate)


def dispatch(rule_name: str, subtotal: float, tax_rate: float) -> float:
    """Demonstrate a runtime-selected function that static analysis cannot resolve."""
    return globals()[rule_name](subtotal, tax_rate)
