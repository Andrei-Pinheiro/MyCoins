from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Output(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60, pattern=r"\S")


class CategoryOut(Output):
    id: str
    name: str
    color: str
    icon: str
    archived_at: datetime | None = None


class CardCreate(BaseModel):
    name: str = Field(min_length=1, max_length=60, pattern=r"\S")
    issuer: str = Field(default="", max_length=30)
    last_four: str = Field(default="", pattern=r"^(\d{4})?$")
    closing_day: int = Field(ge=1, le=31)
    due_day: int = Field(ge=1, le=31)
    color: str = Field(default="#166b50", pattern=r"^#[0-9a-fA-F]{6}$")
    limit_cents: int | None = Field(default=None, ge=0, le=9000000000000)


class CardOut(CardCreate, Output):
    id: str
    archived_at: datetime | None = None


class InlineParticipant(BaseModel):
    contact_id: str | None = None
    new_contact_name: str | None = Field(default=None, min_length=1, max_length=60, pattern=r"\S")
    amount_cents: int | None = Field(default=None, gt=0, strict=True)
    percentage_bps: int | None = Field(default=None, gt=0, le=10000, strict=True)

    @model_validator(mode="after")
    def one_contact(self):
        if self.contact_id and self.new_contact_name:
            raise ValueError("Informe um contato existente ou um novo nome")
        return self


class InlineDivision(BaseModel):
    mode: Literal["equal", "fixed", "percent"]
    participants: list[InlineParticipant] = Field(min_length=2, max_length=100)


class ExpenseCreate(BaseModel):
    description: str = Field(min_length=1, max_length=100, pattern=r"\S")
    category_id: str
    card_id: str | None = None
    purchase_date: date
    total_cents: int = Field(gt=0, le=1_000_000_000_000, strict=True)
    quantity: int = Field(default=1, ge=1, le=1000, strict=True)
    unit_amount_cents: int | None = Field(default=None, gt=0, le=1_000_000_000_000, strict=True)
    is_fixed: bool = False
    installment_count: int = Field(default=1, ge=1, le=360, strict=True)
    division: InlineDivision | None = None

    @model_validator(mode="after")
    def valid_count(self):
        if self.total_cents < self.installment_count:
            raise ValueError("Cada parcela deve ter pelo menos um centavo")
        if self.unit_amount_cents is None:
            if self.total_cents % self.quantity:
                raise ValueError("Informe o valor unitário para esta quantidade")
            self.unit_amount_cents = self.total_cents // self.quantity
        if self.unit_amount_cents * self.quantity != self.total_cents:
            raise ValueError("O total deve corresponder ao valor unitário multiplicado pela quantidade")
        return self


class InstallmentOut(Output):
    id: str
    number: int
    amount_cents: int
    paid_cents: int
    due_date: date


class ExpenseOut(Output):
    id: str
    description: str
    category_id: str
    card_id: str | None
    purchase_date: date
    total_cents: int
    quantity: int
    unit_amount_cents: int
    is_fixed: bool
    installment_count: int
    installments: list[InstallmentOut]


class FixedExpenseUpdate(BaseModel):
    is_fixed: bool


class PaymentCreate(BaseModel):
    amount_cents: int = Field(gt=0, le=1_000_000_000_000, strict=True)
    paid_at: date


class IncomeCreate(BaseModel):
    description: str = Field(min_length=1, max_length=100, pattern=r"\S")
    amount_cents: int = Field(gt=0, le=1_000_000_000_000, strict=True)
    income_date: date
    type: Literal["salary", "other"]


class IncomeOut(IncomeCreate, Output):
    id: str
