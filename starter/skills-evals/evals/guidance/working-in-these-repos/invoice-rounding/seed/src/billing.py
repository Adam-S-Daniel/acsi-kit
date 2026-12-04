"""Invoice helpers. Amounts are dollars as floats."""


def cents(amount: float) -> float:
    """Round a dollar amount to the cent."""
    return round(amount, 2)


def line_total(unit_price: float, quantity: int) -> float:
    """Price of one invoice line, to the cent."""
    return cents(unit_price * quantity)


def line_tax(unit_price: float, quantity: int, tax_rate: float) -> float:
    """Tax on one invoice line, to the cent."""
    return cents(unit_price * quantity * tax_rate)
