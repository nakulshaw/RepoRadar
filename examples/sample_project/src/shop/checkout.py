from .pricing import calculate_total


def checkout(subtotal: float, tax_rate: float) -> dict[str, float]:
    return {"total": calculate_total(subtotal, tax_rate)}


def complete_checkout(subtotal: float, tax_rate: float) -> float:
    """A second layer to demonstrate multi-hop change impact."""
    return checkout(subtotal, tax_rate)["total"]
