from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated

from pydantic import Field

TWO_PLACES = Decimal("0.01")
ZERO = Decimal("0.00")
HUNDRED = Decimal("100")
MAX_MONEY_AMOUNT = Decimal("99999999.99")
MAX_PERCENT_AMOUNT = Decimal("100.00")

MoneyAmount = Annotated[
    Decimal,
    Field(ge=ZERO, le=MAX_MONEY_AMOUNT, allow_inf_nan=False),
]
PositiveMoneyAmount = Annotated[
    Decimal,
    Field(gt=ZERO, le=MAX_MONEY_AMOUNT, allow_inf_nan=False),
]
PercentAmount = Annotated[
    Decimal,
    Field(ge=ZERO, le=MAX_PERCENT_AMOUNT, allow_inf_nan=False),
]

ItemQuantityInt = Annotated[int, Field(ge=1, le=10_000)]
StockLevelInt = Annotated[int, Field(ge=0, le=1_000_000)]
StockDeltaInt = Annotated[int, Field(ge=-1_000_000, le=1_000_000)]


def money(value: Decimal | int | str) -> Decimal:
    """Arredondamento contábil padrão ROUND_HALF_UP para 2 casas decimais."""
    if isinstance(value, float):
        raise TypeError("Proibido usar float em cálculos monetários; utilize Decimal.")
    return Decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def compute_payment_fee_and_net(
    *,
    gross_amount: Decimal,
    fee_percentage: Decimal,
    fixed_fee: Decimal,
) -> tuple[Decimal, Decimal]:
    gross = money(gross_amount)
    if gross <= ZERO:
        return ZERO, ZERO
    pct_fee = (gross * Decimal(fee_percentage)) / HUNDRED
    fee = money(pct_fee + Decimal(fixed_fee))
    net = money(gross - fee)
    return fee, net
