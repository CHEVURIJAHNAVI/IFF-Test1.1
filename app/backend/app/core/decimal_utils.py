"""Exact Python Decimal utilities and standard State 2 API response envelopes."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
import uuid

Q_MONEY = Decimal("0.00000001")
Q_MONEY_2 = Decimal("0.01")
Q_QTY = Decimal("0.00000001")
Q_PCT = Decimal("0.000001")
ZERO = Decimal("0")
ONE = Decimal("1")


def D(value: Any, default: str = "0") -> Decimal:
    """Safely convert strings, ints, or Decimals to exact Decimal without float ambiguity."""
    if value is None or value == "":
        return Decimal(default)
    if isinstance(value, Decimal):
        return value
    try:
        # Convert floats via str() so intermediate binary repr never leaks into calculations
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        return Decimal(default)


def q_money(value: Decimal, places: int = 2) -> Decimal:
    quant = Q_MONEY_2 if places == 2 else Decimal("1." + "0" * places) if places > 0 else Decimal("1")
    return value.quantize(quant, rounding=ROUND_HALF_UP)


def q_precision(value: Decimal) -> Decimal:
    return value.quantize(Q_MONEY, rounding=ROUND_HALF_UP)


def d_str(value: Any, places: int = 2) -> str:
    """Format Decimal as exact string for API payloads."""
    dec = D(value)
    return format(q_money(dec, places=places), f".{places}f")


def d_exact_str(value: Any) -> str:
    dec = q_precision(D(value))
    txt = format(dec.normalize(), "f")
    if "." not in txt:
        return f"{txt}.00"
    int_part, frac_part = txt.split(".", 1)
    if len(frac_part) < 2:
        frac_part = frac_part.ljust(2, "0")
    return f"{int_part}.{frac_part}"


def new_correlation_id() -> str:
    return f"corr-{uuid.uuid4().hex[:12]}"


def build_financial_metric(
    *,
    amount: Any,
    currency: str = "USD",
    quantity: Any = "0",
    uom: str = "KG",
    calculation_method: str,
    period: str,
    source_references: List[str],
    run_id: str,
    policy_version: str = "TP-POL-2025.01",
    correlation_id: Optional[str] = None,
    places: int = 2,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build standard explainable financial output contract using Decimal strings."""
    payload: Dict[str, Any] = {
        "amount": d_str(amount, places=places),
        "amount_exact": d_exact_str(amount),
        "currency": currency,
        "quantity": d_str(quantity, places=4),
        "uom": uom,
        "calculation_method": calculation_method,
        "period": period,
        "source_references": source_references,
        "run_id": run_id,
        "policy_version": policy_version,
        "correlation_id": correlation_id or new_correlation_id(),
    }
    if extra:
        payload.update(extra)
    return payload
