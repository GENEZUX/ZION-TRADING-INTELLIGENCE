from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


def number(value):
    if isinstance(value, bool) or value is None:
        raise ValueError("invalid number")
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("invalid number")
    if not d.is_finite():
        raise ValueError("nonfinite number")
    return d


@dataclass(frozen=True)
class RiskLimits:
    max_order_usd: str = "10"
    max_daily_loss_usd: str = "20"
    max_total_exposure_usd: str = "100"
    max_quote_age_seconds: int = 30


def evaluate_order(*, side, amount_usd, available_usd, daily_loss_usd,
                   exposure_usd, quote_age_seconds, order_id, known_order_ids,
                   limits=RiskLimits(), emergency_stop=False,
                   market_enabled=False):

    def deny(reason):
        return {"allowed": False, "reason": reason}

    if emergency_stop:
        return deny("EMERGENCY_STOP")
    if not market_enabled:
        return deny("MARKET_DISABLED")
    if not isinstance(order_id, str) or not order_id.strip():
        return deny("MISSING_ORDER_ID")
    if known_order_ids is None:
        return deny("MISSING_ORDER_HISTORY")
    try:
        if order_id in known_order_ids:
            return deny("DUPLICATE_ORDER")
    except (TypeError, ValueError):
        return deny("INVALID_ORDER_HISTORY")
    if side not in ("BUY", "SELL"):
        return deny("INVALID_SIDE")

    try:
        amount = number(amount_usd)
        balance = number(available_usd)
        loss = number(daily_loss_usd)
        exposure = number(exposure_usd)
        age = number(quote_age_seconds)
        max_order = number(limits.max_order_usd)
        max_loss = number(limits.max_daily_loss_usd)
        max_exposure = number(limits.max_total_exposure_usd)
        max_age = number(limits.max_quote_age_seconds)
    except (ValueError, TypeError, AttributeError):
        return deny("INVALID_DATA")

    if amount <= 0 or balance < 0 or loss < 0 or exposure < 0 or age < 0:
        return deny("INVALID_DATA")
    if min(max_order, max_loss, max_exposure, max_age) <= 0:
        return deny("INVALID_LIMITS")
    if age > max_age:
        return deny("STALE_QUOTE")
    if loss >= max_loss:
        return deny("DAILY_LOSS_LIMIT")
    if amount > max_order:
        return deny("ORDER_LIMIT")
    if amount > balance:
        return deny("INSUFFICIENT_BALANCE")
    if exposure + amount > max_exposure:
        return deny("EXPOSURE_LIMIT")

    return {"allowed": True, "reason": "PRELIMINARY_CHECK_PASSED"}
