"""Discount calculations for the sample shop."""


def apply_discount(amount: float, rate: float) -> float:
    return amount * (1 - rate)
