from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.enums import (
    CashFlowDirection,
    CommissionRuleTargetType,
    CommissionStatus,
    FinancialTransactionCategory,
    FinancialTransactionType,
    PaymentMethodCode,
    PiercingItemType,
    PiercingServiceCategory,
    SaleItemKind,
    SaleStatus,
)
from app.core.money import (
    ItemQuantityInt,
    MoneyAmount,
    PercentAmount,
    PositiveMoneyAmount,
)


def _ensure_tz_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        raise ValueError("Data/hora deve incluir fuso horário explícito (ISO 8601).")
    return dt.astimezone(timezone.utc)


class SaleItemCheckoutInput(BaseModel):
    item_kind: SaleItemKind
    service_id: uuid.UUID | None = None
    product_id: uuid.UUID | None = None
    professional_id: uuid.UUID | None = None
    quantity: ItemQuantityInt = 1
    unit_price: MoneyAmount | None = None
    discount_amount: MoneyAmount = Decimal("0.00")

    @model_validator(mode="after")
    def validate_exclusive_references(self) -> SaleItemCheckoutInput:
        if self.item_kind == SaleItemKind.PIERCING_SERVICE:
            if self.service_id is None or self.product_id is not None:
                raise ValueError(
                    "PIERCING_SERVICE exige service_id preenchido e product_id nulo."
                )
        elif self.item_kind == SaleItemKind.PIERCING_PRODUCT:
            if self.product_id is None or self.service_id is not None:
                raise ValueError(
                    "PIERCING_PRODUCT exige product_id preenchido e service_id nulo."
                )
        elif self.item_kind == SaleItemKind.TATTOO_SESSION:
            if self.service_id is not None or self.product_id is not None:
                raise ValueError(
                    "TATTOO_SESSION exige service_id e product_id nulos."
                )
        return self


class SalePaymentCheckoutInput(BaseModel):
    method: PaymentMethodCode
    amount: PositiveMoneyAmount


class SaleCheckoutRequest(BaseModel):
    client_id: uuid.UUID | None = None
    appointment_id: uuid.UUID | None = None
    professional_id: uuid.UUID | None = None
    discount_amount: MoneyAmount = Decimal("0.00")
    items: list[SaleItemCheckoutInput] = Field(..., min_length=1, max_length=100)
    payments: list[SalePaymentCheckoutInput] = Field(
        default_factory=list, max_length=100
    )
    sold_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("sold_at")
    @classmethod
    def check_sold_tz(cls, v: datetime | None) -> datetime | None:
        return _ensure_tz_utc(v)


class SaleRefundRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=255)
    refund_deposit: bool = False


class SalePaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    method: PaymentMethodCode
    is_deposit: bool
    gross_amount: Decimal
    fee_percentage_snapshot: Decimal
    fee_amount: Decimal
    net_amount: Decimal
    paid_at: datetime


class SaleItemStaffResponse(BaseModel):
    """DTO de item de venda para RECEPTION — omite `unit_cost_snapshot`."""

    id: uuid.UUID
    item_kind: SaleItemKind
    service_id: uuid.UUID | None
    product_id: uuid.UUID | None
    professional_id: uuid.UUID | None
    description_snapshot: str
    quantity: int
    unit_price: Decimal
    discount_amount: Decimal
    total_item_amount: Decimal


class SaleItemOwnerResponse(SaleItemStaffResponse):
    """DTO exclusivo OWNER — inclui `unit_cost_snapshot` e rastreabilidade de comissão."""

    unit_cost_snapshot: Decimal
    commission_pct_snapshot: Decimal = Decimal("0.00")
    commission_amount: Decimal = Decimal("0.00")
    commission_rule_label: str | None = None


class SaleStaffResponse(BaseModel):
    """DTO de venda para RECEPTION — omite `total_cost_snapshot` e custos de itens."""

    id: uuid.UUID
    studio_id: uuid.UUID
    client_id: uuid.UUID | None
    client_name: str | None
    appointment_id: uuid.UUID | None
    professional_id: uuid.UUID | None
    professional_name: str | None
    status: SaleStatus
    competence_date: date
    subtotal_amount: Decimal
    discount_amount: Decimal
    deposit_deducted_amount: Decimal
    total_due_amount: Decimal
    notes: str | None
    refunded_at: datetime | None
    refund_reason: str | None
    created_at: datetime
    items: list[SaleItemStaffResponse]
    payments: list[SalePaymentResponse]


class SaleOwnerResponse(BaseModel):
    """DTO de venda exclusivo OWNER — inclui `total_cost_snapshot` e custos congelados."""

    id: uuid.UUID
    studio_id: uuid.UUID
    client_id: uuid.UUID | None
    client_name: str | None
    appointment_id: uuid.UUID | None
    professional_id: uuid.UUID | None
    professional_name: str | None
    status: SaleStatus
    competence_date: date
    subtotal_amount: Decimal
    discount_amount: Decimal
    deposit_deducted_amount: Decimal
    total_due_amount: Decimal
    total_cost_snapshot: Decimal
    notes: str | None
    refunded_at: datetime | None
    refund_reason: str | None
    created_at: datetime
    items: list[SaleItemOwnerResponse]
    payments: list[SalePaymentResponse]


class CommissionItemResponse(BaseModel):
    id: uuid.UUID
    studio_id: uuid.UUID
    professional_id: uuid.UUID
    professional_name: str
    sale_id: uuid.UUID
    sale_item_id: uuid.UUID | None
    item_kind: SaleItemKind
    description: str
    base_amount: Decimal
    commission_pct_snapshot: Decimal
    commission_amount: Decimal
    commission_rule_label: str | None = None
    status: CommissionStatus
    paid_at: datetime | None
    payout_transaction_id: uuid.UUID | None
    created_at: datetime


class CommissionRuleCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    professional_id: uuid.UUID | None = None
    target_type: CommissionRuleTargetType
    service_id: uuid.UUID | None = None
    service_category: PiercingServiceCategory | None = None
    product_id: uuid.UUID | None = None
    product_item_type: PiercingItemType | None = None
    commission_pct: PercentAmount
    is_active: bool = True


class CommissionRuleUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    professional_id: uuid.UUID | None = None
    target_type: CommissionRuleTargetType | None = None
    service_id: uuid.UUID | None = None
    service_category: PiercingServiceCategory | None = None
    product_id: uuid.UUID | None = None
    product_item_type: PiercingItemType | None = None
    commission_pct: PercentAmount | None = None
    is_active: bool | None = None


class CommissionRuleResponse(BaseModel):
    id: uuid.UUID
    studio_id: uuid.UUID
    name: str
    professional_id: uuid.UUID | None
    professional_name: str | None
    target_type: CommissionRuleTargetType
    service_id: uuid.UUID | None
    service_name: str | None
    service_category: PiercingServiceCategory | None
    product_id: uuid.UUID | None
    product_name: str | None
    product_item_type: PiercingItemType | None
    target_display_label: str
    commission_pct: Decimal
    studio_pct: Decimal
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CommissionResolvePreviewResponse(BaseModel):
    professional_id: uuid.UUID
    professional_name: str
    item_kind: SaleItemKind
    commission_pct: Decimal
    studio_pct: Decimal
    rule_label: str
    matched_rule_id: uuid.UUID | None
    source: str


class MyCommissionsSummaryResponse(BaseModel):
    pending_total: Decimal
    paid_total: Decimal
    reversed_total: Decimal
    items: list[CommissionItemResponse]


class CommissionPayoutRequest(BaseModel):
    professional_id: uuid.UUID
    commission_ids: list[uuid.UUID] = Field(..., min_length=1, max_length=100)
    payment_method: PaymentMethodCode = PaymentMethodCode.PIX
    notes: str | None = Field(default=None, max_length=255)


class CommissionPayoutResponse(BaseModel):
    payout_transaction_id: uuid.UUID
    professional_id: uuid.UUID
    total_paid_amount: Decimal
    paid_count: int
    paid_at: datetime


ManualCategoryAllowed = Literal[
    "FIXED_EXPENSE",
    "VARIABLE_EXPENSE",
    "INVENTORY_PURCHASE",
    "OTHER_INCOME",
]


class ManualTransactionCreateRequest(BaseModel):
    category: ManualCategoryAllowed
    description: str = Field(..., min_length=2, max_length=255)
    amount: PositiveMoneyAmount
    payment_method: PaymentMethodCode | None = PaymentMethodCode.PIX
    competence_date: date | None = None
    paid_at: datetime | None = None

    @field_validator("paid_at")
    @classmethod
    def check_paid_tz(cls, v: datetime | None) -> datetime | None:
        return _ensure_tz_utc(v)


class ReverseTransactionRequest(BaseModel):
    reason: str = Field(..., min_length=2, max_length=255)


class FinancialTransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    studio_id: uuid.UUID
    type: FinancialTransactionType
    category: FinancialTransactionCategory
    cash_flow_direction: CashFlowDirection
    payment_method: PaymentMethodCode | None
    description: str
    gross_amount: Decimal
    fee_amount: Decimal
    net_amount: Decimal
    competence_date: date
    paid_at: datetime
    reference_sale_id: uuid.UUID | None
    reference_payment_id: uuid.UUID | None
    reference_appointment_id: uuid.UUID | None
    reversed_transaction_id: uuid.UUID | None
    created_by: uuid.UUID | None
    created_at: datetime


class CashflowPeriodSummaryResponse(BaseModel):
    total_inflows: Decimal
    total_outflows: Decimal
    net_balance: Decimal
    transactions: list[FinancialTransactionResponse]


class PaymentMethodBreakdownItem(BaseModel):
    method: PaymentMethodCode
    gross_amount: Decimal
    fee_amount: Decimal
    net_amount: Decimal
    count: int


class DailyRegisterResponse(BaseModel):
    """
    Caixa Operacional do Dia (OWNER e RECEPTION).
    Omite estritamente qualquer campo de CMV, custo, despesa do estúdio ou lucro líquido.
    """

    date: date
    timezone: str
    completed_sales_count: int
    deposits_received_count: int
    sales_checkout_gross: Decimal
    deposits_received_gross: Decimal
    refunds_outflow_total: Decimal
    net_operational_cash: Decimal
    by_payment_method: list[PaymentMethodBreakdownItem]
    sales: list[SaleStaffResponse]


class ProfessionalPerformanceItem(BaseModel):
    professional_id: uuid.UUID
    professional_name: str
    items_count: int
    gross_revenue_generated: Decimal
    commissions_generated: Decimal


class ExecutiveDashboardResponse(BaseModel):
    date_from: date
    date_to: date
    timezone: str
    gross_revenue: Decimal
    cash_inflow_net: Decimal
    payment_fees_total: Decimal
    jewelry_cogs_total: Decimal
    commissions_generated_total: Decimal
    commissions_pending_total: Decimal
    operating_expenses_total: Decimal
    estimated_net_profit: Decimal
    completed_sales_count: int
    average_ticket: Decimal
    by_payment_method: list[PaymentMethodBreakdownItem]
    by_professional: list[ProfessionalPerformanceItem]


class SaleReceiptLineItem(BaseModel):
    """Linha do comprovante de venda — sem campos de custo ou comissão."""

    id: uuid.UUID
    item_kind: SaleItemKind
    description: str
    quantity: int
    unit_price: Decimal
    discount_amount: Decimal
    total_item_amount: Decimal


class SaleReceiptPaymentItem(BaseModel):
    """Pagamento exibido ao cliente no recibo — sem taxas internas de adquirência."""

    id: uuid.UUID
    method: PaymentMethodCode
    is_deposit: bool
    amount: Decimal
    paid_at: datetime


class SaleReceiptAftercareItem(BaseModel):
    service_id: uuid.UUID
    service_name: str
    anatomical_site: str
    aftercare_instructions: str | None
    return_days_downsize: int | None


class SaleReceiptResponse(BaseModel):
    """
    Comprovante de Venda + Orientações Pós-Piercing (OWNER e RECEPTION).
    Omite estritamente cost_price, unit_cost_snapshot, total_cost_snapshot e comissões.
    """

    sale_id: uuid.UUID
    receipt_code: str
    status: SaleStatus
    competence_date: date
    issued_at: datetime
    studio_name: str
    studio_document: str | None
    studio_phone: str | None
    timezone: str
    client_name: str | None
    client_whatsapp: str | None
    professional_name: str | None
    subtotal_amount: Decimal
    discount_amount: Decimal
    deposit_deducted_amount: Decimal
    total_due_amount: Decimal
    notes: str | None
    items: list[SaleReceiptLineItem]
    payments: list[SaleReceiptPaymentItem]
    aftercare_guides: list[SaleReceiptAftercareItem]
    downsize_reminder_date: date | None
