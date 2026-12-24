from a import total
from b import fee


def test_total():
    assert total([1, 2, 3]) == 6


def test_fee():
    assert fee(100) == 2.0
