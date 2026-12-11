from shop.pricing import calculate_total, dispatch


def test_calculate_total():
    assert abs(calculate_total(100, 0.1) - 99) < 1e-9


def test_runtime_dispatch():
    assert abs(dispatch("calculate_total", 100, 0.1) - 99) < 1e-9
