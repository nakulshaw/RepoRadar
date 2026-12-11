from shop.checkout import checkout, complete_checkout


def test_checkout_uses_pricing():
    assert abs(checkout(100, 0.1)["total"] - 99) < 1e-9


def test_complete_checkout_reaches_pricing():
    assert abs(complete_checkout(100, 0.1) - 99) < 1e-9
