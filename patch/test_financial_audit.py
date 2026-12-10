from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")


def money(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def line_total(unit, quantity):
    return money(Decimal(str(unit)) * Decimal(str(quantity)))


cases = [
    (Decimal("0.10"), 3, Decimal("0.30")),
    (Decimal("19.99"), 3, Decimal("59.97")),
    (Decimal("33.33"), 3, Decimal("99.99")),
    (Decimal("12.345"), 1, Decimal("12.35")),
]
for unit, quantity, expected in cases:
    actual = line_total(unit, quantity)
    assert actual == expected, (actual, expected)

assert money(Decimal("0.1") + Decimal("0.2")) == Decimal("0.30")
assert line_total("100.00", 0) == Decimal("0.00")
print("financial decimal tests: 6/6 passed")
