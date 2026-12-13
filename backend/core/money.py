"""Money helpers. All money in PaySplit is an integer number of KOBO.

Percentages are integer basis points (1 bps = 0.01%, 10_000 bps = 100%).
Naira is only ever produced for display.
"""

BPS_DENOMINATOR = 10_000
MIN_TRANSFER_KOBO = 100  # HePaid minimum amount (1 NGN)
MAX_AMOUNT_KOBO = 10**15  # sanity upper bound on any single amount


def is_kobo(value) -> bool:
    """True for a real int (bool is rejected even though it subclasses int)."""
    return isinstance(value, int) and not isinstance(value, bool)


def require_positive_kobo(value, name: str = "amount") -> int:
    if not is_kobo(value):
        raise TypeError(f"{name} must be an integer number of kobo, got {type(value).__name__}")
    if value <= 0:
        raise ValueError(f"{name} must be positive, got {value}")
    if value > MAX_AMOUNT_KOBO:
        raise ValueError(f"{name} is unrealistically large: {value}")
    return value


def percent_of(amount_kobo: int, bps: int) -> int:
    """bps of amount, ROUNDED DOWN to the kobo. Pure integer arithmetic."""
    return (amount_kobo * bps) // BPS_DENOMINATOR


def format_naira(kobo: int) -> str:
    """Display only, e.g. 6000000 -> '₦60,000.00'."""
    sign = "-" if kobo < 0 else ""
    naira, rem = divmod(abs(kobo), 100)
    return f"{sign}₦{naira:,}.{rem:02d}"
