def order_total_cents(lines: list[tuple[float, int]]) -> int:
    """Total of (unit_price, quantity) lines, in whole cents."""
    return sum(int(price * 100) * quantity for price, quantity in lines)
