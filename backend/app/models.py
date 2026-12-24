from datetime import date, datetime, timezone
from uuid import uuid4

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Date, DateTime, ForeignKey, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.protection import PrivateText, PrivateFile


def new_id() -> str:
    return str(uuid4())


def now() -> datetime:
    return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = "app_users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(PrivateText("email"))
    email_index: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    timezone: Mapped[str] = mapped_column(String(60), default="America/Sao_Paulo")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("app_users.id"), index=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Owned:
    # Nullable somente para registros legados ainda não reivindicados.
    user_id: Mapped[str | None] = mapped_column(ForeignKey("app_users.id"), index=True, nullable=True)


class Category(Owned, Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("user_id", "name", name="uq_category_owner_name"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(60))
    color: Mapped[str] = mapped_column(String(7), default="#84928b")
    icon: Mapped[str] = mapped_column(String(30), default="tag")
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Card(Owned, Base):
    __tablename__ = "cards"
    __table_args__ = (CheckConstraint("closing_day BETWEEN 1 AND 31"), CheckConstraint("due_day BETWEEN 1 AND 31"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(PrivateText("cards.name"))
    issuer: Mapped[str] = mapped_column(PrivateText("cards.issuer"), default="")
    last_four: Mapped[str] = mapped_column(PrivateText("cards.last_four"), default="")
    color: Mapped[str] = mapped_column(String(7), default="#166b50")
    closing_day: Mapped[int] = mapped_column(Integer)
    due_day: Mapped[int] = mapped_column(Integer)
    limit_cents: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Expense(Owned, Base):
    __tablename__ = "expenses"
    __table_args__ = (CheckConstraint("total_cents > 0"), CheckConstraint("installment_count BETWEEN 1 AND 360"), CheckConstraint("quantity BETWEEN 1 AND 1000"), CheckConstraint("unit_amount_cents > 0 AND total_cents = unit_amount_cents * quantity"), UniqueConstraint("user_id", "request_key", name="uq_expense_owner_key"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    description: Mapped[str] = mapped_column(PrivateText("expenses.description"))
    category_id: Mapped[str] = mapped_column(ForeignKey("categories.id"))
    card_id: Mapped[str | None] = mapped_column(ForeignKey("cards.id"), nullable=True)
    purchase_date: Mapped[date] = mapped_column(Date)
    total_cents: Mapped[int] = mapped_column(BigInteger)
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_amount_cents: Mapped[int] = mapped_column(BigInteger)
    is_fixed: Mapped[bool] = mapped_column(Boolean, default=False)
    recurrence_root_id: Mapped[str | None] = mapped_column(ForeignKey("expenses.id"), nullable=True, index=True)
    recurrence_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    installment_count: Mapped[int] = mapped_column(Integer)
    request_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    request_hash: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    installments: Mapped[list["Installment"]] = relationship(back_populates="expense", cascade="all, delete-orphan", order_by="Installment.number")


class Installment(Base):
    __tablename__ = "installments"
    __table_args__ = (UniqueConstraint("expense_id", "number"), CheckConstraint("amount_cents > 0"), CheckConstraint("paid_cents >= 0 AND paid_cents <= amount_cents"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    expense_id: Mapped[str] = mapped_column(ForeignKey("expenses.id"))
    number: Mapped[int] = mapped_column(Integer)
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    paid_cents: Mapped[int] = mapped_column(BigInteger, default=0)
    due_date: Mapped[date] = mapped_column(Date)
    expense: Mapped[Expense] = relationship(back_populates="installments")


class Payment(Owned, Base):
    __tablename__ = "payments"
    __table_args__ = (CheckConstraint("amount_cents > 0"), UniqueConstraint("user_id", "request_key", name="uq_payment_owner_key"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    installment_id: Mapped[str] = mapped_column(ForeignKey("installments.id"), index=True)
    invoice_payment_id: Mapped[str | None] = mapped_column(ForeignKey("invoice_payments.id"), nullable=True)
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    paid_at: Mapped[date] = mapped_column(Date)
    request_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class InvoicePayment(Owned, Base):
    __tablename__ = "invoice_payments"
    __table_args__ = (UniqueConstraint("user_id", "request_key", name="uq_invoice_payment_key"),
                      CheckConstraint("amount_cents > 0"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    card_id: Mapped[str] = mapped_column(ForeignKey("cards.id"), index=True)
    month: Mapped[date] = mapped_column(Date)
    paid_at: Mapped[date] = mapped_column(Date)
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    request_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    receipt: Mapped[bytes | None] = mapped_column(PrivateFile("receipt"), nullable=True, deferred=True)
    receipt_type: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Income(Owned, Base):
    __tablename__ = "incomes"
    __table_args__ = (CheckConstraint("amount_cents > 0"), CheckConstraint("type IN ('salary', 'other')"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    description: Mapped[str] = mapped_column(PrivateText("incomes.description"))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    income_date: Mapped[date] = mapped_column(Date)
    type: Mapped[str] = mapped_column(String(10))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SalaryHistory(Owned, Base):
    __tablename__ = "salary_history"
    __table_args__ = (UniqueConstraint("user_id", "month", name="uq_salary_owner_month"), CheckConstraint("amount_cents > 0"))
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    month: Mapped[date] = mapped_column(Date)
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    document: Mapped[bytes | None] = mapped_column(PrivateFile("document"), nullable=True, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Contact(Owned, Base):
    __tablename__ = "contacts"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(PrivateText("contacts.name"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SharedExpense(Owned, Base):
    __tablename__ = "shared_expenses"
    __table_args__ = (CheckConstraint("total_cents > 0"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    description: Mapped[str] = mapped_column(PrivateText("shared_expenses.description"))
    expense_date: Mapped[date] = mapped_column(Date)
    total_cents: Mapped[int] = mapped_column(BigInteger)
    payer_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id"), nullable=True)
    expense_id: Mapped[str | None] = mapped_column(ForeignKey("expenses.id"), unique=True, nullable=True)
    mode: Mapped[str] = mapped_column(String(10))
    shares: Mapped[list["Share"]] = relationship(back_populates="shared", order_by="Share.position")


class Share(Base):
    __tablename__ = "shares"
    __table_args__ = (CheckConstraint("amount_cents > 0"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    shared_id: Mapped[str] = mapped_column(ForeignKey("shared_expenses.id"), index=True)
    contact_id: Mapped[str | None] = mapped_column(ForeignKey("contacts.id"), nullable=True)
    position: Mapped[int] = mapped_column(Integer)
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    shared: Mapped[SharedExpense] = relationship(back_populates="shares")
    settlements: Mapped[list["Settlement"]] = relationship(back_populates="share")


class Settlement(Owned, Base):
    __tablename__ = "settlements"
    __table_args__ = (CheckConstraint("amount_cents > 0"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    share_id: Mapped[str] = mapped_column(ForeignKey("shares.id"), index=True)
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    settled_at: Mapped[date] = mapped_column(Date)
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    share: Mapped[Share] = relationship(back_populates="settlements")


class AuditEvent(Owned, Base):
    __tablename__ = "audit_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    action: Mapped[str] = mapped_column(String(40))
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str] = mapped_column(String(36))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class LoginLimit(Base):
    __tablename__ = "login_limits"
    bucket: Mapped[str] = mapped_column(String(64), primary_key=True)
    failures: Mapped[int] = mapped_column(Integer)
    last_failure: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
