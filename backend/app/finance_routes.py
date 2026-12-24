import hashlib
import json
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Response
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.auth import CurrentUser, Db
from app.calculations import add_months, schedule
from app.models import Card, Category, Expense, Income, Installment, InvoicePayment, Payment, SharedExpense, now
from app.ownership import audit, owned
from app.schemas import (CardCreate, CardOut, CategoryCreate, CategoryOut, ExpenseCreate, FixedExpenseUpdate,
                         ExpenseOut, IncomeCreate, IncomeOut, InstallmentOut, PaymentCreate, Output)
from datetime import date, datetime

router = APIRouter(prefix="/v1")
Key = Annotated[str | None, Header(max_length=100)]


def commit(db, message="Conflito ao salvar"):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, message) from None


@router.get("/categories", response_model=list[CategoryOut])
def categories(db: Db, user: CurrentUser):
    return db.scalars(select(Category).where(Category.user_id == user.id).order_by(Category.name)).all()


@router.post("/categories", response_model=CategoryOut, status_code=201)
def add_category(data: CategoryCreate, db: Db, user: CurrentUser):
    item = Category(user_id=user.id, name=data.name.strip(), color="#84928b", icon="tag")
    db.add(item)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Categoria já cadastrada") from None
    audit(db, user.id, "create", "category", item.id)
    commit(db, "Categoria já cadastrada")
    return item


@router.put("/categories/{id}", response_model=CategoryOut)
def edit_category(id: str, data: CategoryCreate, db: Db, user: CurrentUser):
    item = owned(db, Category, id, user.id)
    item.name = data.name.strip()
    audit(db, user.id, "update", "category", id)
    commit(db, "Categoria já cadastrada")
    return item


def set_archive(db, user, model, id, entity, archived):
    item = owned(db, model, id, user.id)
    item.archived_at = now() if archived else None
    audit(db, user.id, "archive" if archived else "restore", entity, id)
    commit(db)
    return item


@router.delete("/categories/{id}", status_code=204)
def archive_category(id: str, db: Db, user: CurrentUser):
    set_archive(db, user, Category, id, "category", True)


@router.post("/categories/{id}/restore", response_model=CategoryOut)
def restore_category(id: str, db: Db, user: CurrentUser):
    return set_archive(db, user, Category, id, "category", False)


@router.get("/cards", response_model=list[CardOut])
def cards(db: Db, user: CurrentUser):
    items = db.scalars(select(Card).where(Card.user_id == user.id))
    return sorted(items, key=lambda item: item.name.casefold())


@router.post("/cards", response_model=CardOut, status_code=201)
def add_card(data: CardCreate, db: Db, user: CurrentUser):
    item = Card(user_id=user.id, **data.model_dump())
    db.add(item)
    db.flush()
    audit(db, user.id, "create", "card", item.id)
    commit(db)
    return item


@router.put("/cards/{id}", response_model=CardOut)
def edit_card(id: str, data: CardCreate, db: Db, user: CurrentUser):
    item = owned(db, Card, id, user.id)
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    audit(db, user.id, "update", "card", id)
    commit(db)
    return item


@router.delete("/cards/{id}", status_code=204)
def archive_card(id: str, db: Db, user: CurrentUser):
    item = owned(db, Card, id, user.id, lock=True)
    # Inclui gastos cancelados para preservar todo o histórico.
    if db.scalar(select(Expense.id).where(Expense.card_id == id).limit(1)) or db.scalar(
        select(InvoicePayment.id).where(InvoicePayment.card_id == id).limit(1)
    ):
        raise HTTPException(409, "Cartão possui gastos ou pagamentos vinculados e não pode ser excluído")
    db.delete(item)
    audit(db, user.id, "delete", "card", id)
    commit(db, "Cartão possui registros vinculados")


@router.post("/cards/{id}/restore", response_model=CardOut)
def restore_card(id: str, db: Db, user: CurrentUser):
    return set_archive(db, user, Card, id, "card", False)


@router.get("/incomes", response_model=list[IncomeOut])
def incomes(db: Db, user: CurrentUser):
    return db.scalars(select(Income).where(Income.user_id == user.id, Income.cancelled_at.is_(None)).order_by(Income.income_date.desc())).all()


@router.post("/incomes", response_model=IncomeOut, status_code=201)
def add_income(data: IncomeCreate, db: Db, user: CurrentUser):
    item = Income(user_id=user.id, **data.model_dump())
    db.add(item)
    db.flush()
    audit(db, user.id, "create", "income", item.id)
    commit(db)
    return item


@router.put("/incomes/{id}", response_model=IncomeOut)
def edit_income(id: str, data: IncomeCreate, db: Db, user: CurrentUser):
    item = owned(db, Income, id, user.id)
    if item.cancelled_at:
        raise HTTPException(409, "Receita cancelada")
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    audit(db, user.id, "update", "income", id)
    commit(db)
    return item


@router.delete("/incomes/{id}", status_code=204)
def cancel_income(id: str, db: Db, user: CurrentUser):
    item = owned(db, Income, id, user.id)
    if item.cancelled_at:
        raise HTTPException(409, "Receita já cancelada")
    item.cancelled_at = now()
    audit(db, user.id, "cancel", "income", id)
    commit(db)


def expense_query(user_id):
    return select(Expense).options(selectinload(Expense.installments)).where(
        Expense.user_id == user_id, Expense.cancelled_at.is_(None))


def validate_links(db, data, user_id):
    category = owned(db, Category, data.category_id, user_id)
    card = owned(db, Card, data.card_id, user_id) if data.card_id else None
    if category.archived_at or (card and card.archived_at):
        raise HTTPException(409, "Categoria ou cartão arquivado")
    return card


def set_installments(item, data, card):
    item.installments = [
        Installment(number=i, amount_cents=amount, due_date=due, paid_cents=0)
        for i, (amount, due) in enumerate(schedule(data.total_cents, data.installment_count, data.purchase_date, card), 1)
    ]


def create_fixed_occurrence(db, item, root_id, purchase, card):
    occurrence = Expense(user_id=item.user_id, description=item.description,
        category_id=item.category_id, card_id=item.card_id, purchase_date=purchase,
        total_cents=item.total_cents, quantity=item.quantity, unit_amount_cents=item.unit_amount_cents,
        installment_count=item.installment_count, is_fixed=True, recurrence_root_id=root_id)
    set_installments(occurrence, occurrence, card)
    db.add(occurrence)
    db.flush()
    audit(db, item.user_id, "create", "expense", occurrence.id)


def ensure_fixed_series(db, user_id, through):
    """Extend active series through the requested month, under a root lock."""
    roots = db.scalars(select(Expense).where(Expense.user_id == user_id,
        Expense.recurrence_root_id.is_(None), Expense.is_fixed.is_(True),
        Expense.recurrence_end.is_(None), Expense.cancelled_at.is_(None)).with_for_update()).all()
    changed = 0
    for root in roots:
        dates = db.scalars(select(Expense.purchase_date).where(Expense.user_id == user_id,
            Expense.cancelled_at.is_(None),
            or_(Expense.id == root.id, Expense.recurrence_root_id == root.id))).all()
        last = max(dates, default=root.purchase_date)
        offset = (last.year - root.purchase_date.year) * 12 + last.month - root.purchase_date.month + 1
        card = db.get(Card, root.card_id) if root.card_id else None
        while True:
            purchase = add_months(root.purchase_date, offset, root.purchase_date.day)
            if purchase.replace(day=1) > through.replace(day=1):
                break
            create_fixed_occurrence(db, root, root.id, purchase, card)
            changed += 1
            if changed > 2400:
                raise HTTPException(422, "Reduza o intervalo de projeção")
            offset += 1
    if changed:
        db.commit()


def update_fixed_series(db, item, enabled, card):
    """Maintain only occurrences belonging to this series, preserving financial history."""
    root_id = item.recurrence_root_id or item.id
    root = owned(db, Expense, root_id, item.user_id, lock=True)
    group = db.scalars(select(Expense).where(
        Expense.user_id == item.user_id, Expense.cancelled_at.is_(None),
        or_(Expense.id == root_id, Expense.recurrence_root_id == root_id)
    ).with_for_update()).all()
    if enabled:
        root.is_fixed = True
        root.recurrence_end = None
        existing = {e.purchase_date.strftime("%Y-%m") for e in group}
        for offset in range(1, 13):
            purchase = add_months(item.purchase_date, offset, root.purchase_date.day)
            month = purchase.strftime("%Y-%m")
            if month in existing:
                continue
            create_fixed_occurrence(db, item, root_id, purchase, card)
            existing.add(month)
    else:
        next_month = add_months(item.purchase_date.replace(day=1), 1, 1)
        future = [e for e in group if e.purchase_date >= next_month]
        for occurrence in future:
            has_payment = db.scalar(select(Payment.id).join(Installment).where(
                Installment.expense_id == occurrence.id).limit(1))
            has_split = db.scalar(select(SharedExpense.id).where(SharedExpense.expense_id == occurrence.id).limit(1))
            if has_payment or has_split:
                raise HTTPException(409, "Há ocorrências futuras com pagamento ou divisão. Preserve ou resolva esses registros antes de desativar o gasto fixo.")
        for occurrence in future:
            occurrence.cancelled_at = now()
            audit(db, item.user_id, "cancel", "expense", occurrence.id)
        root.recurrence_end = next_month
    item.is_fixed = enabled


@router.post("/expenses/projection", status_code=204)
def project_expenses(db: Db, user: CurrentUser, through: str | None = None):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from app.salary_routes import parse_month
    current = datetime.now(ZoneInfo(user.timezone)).date().replace(day=1)
    horizon = add_months(current, 12, 1)
    if through:
        horizon = max(horizon, parse_month(through))
    if horizon > add_months(current, 120, 1):
        raise HTTPException(422, "Projeção limitada a dez anos")
    ensure_fixed_series(db, user.id, horizon)


@router.get("/expenses", response_model=list[ExpenseOut])
def expenses(db: Db, user: CurrentUser):
    return db.scalars(expense_query(user.id).order_by(Expense.purchase_date.desc(), Expense.id)).all()


@router.post("/expenses", response_model=ExpenseOut, status_code=201)
def add_expense(data: ExpenseCreate, db: Db, user: CurrentUser, response: Response, idempotency_key: Key = None):
    digest = hashlib.sha256(json.dumps(data.model_dump(mode="json", exclude={"division"} if data.division is None else set()),
                                       sort_keys=True).encode()).hexdigest()

    def existing():
        if not idempotency_key:
            return None
        found = db.scalar(select(Expense).where(Expense.user_id == user.id, Expense.request_key == idempotency_key))
        if found and found.request_hash != digest:
            raise HTTPException(409, "Chave de idempotência usada com outros dados")
        return found

    found = existing()
    if found:
        response.status_code = 200
        return found
    card = validate_links(db, data, user.id)
    item = Expense(user_id=user.id, **data.model_dump(exclude={"division"}), request_key=idempotency_key, request_hash=digest)
    set_installments(item, data, card)
    db.add(item)
    try:
        db.flush()
        audit(db, user.id, "create", "expense", item.id)
        if data.is_fixed:
            update_fixed_series(db, item, True, card)
        if data.division:
            from app.shared_routes import create_inline_division
            create_inline_division(data, item, db, user.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        found = existing()
        if found:
            response.status_code = 200
            return found
        raise HTTPException(409, "Conflito ao registrar gasto") from None
    return item


def editable_expense(db, id, user_id):
    item = owned(db, Expense, id, user_id, lock=True)
    if item.cancelled_at:
        raise HTTPException(409, "Gasto cancelado")
    return item


@router.put("/expenses/{id}", response_model=ExpenseOut)
def edit_expense(id: str, data: ExpenseCreate, db: Db, user: CurrentUser):
    if data.division:
        raise HTTPException(422, "A divisão só pode ser criada no cadastro do gasto")
    item = editable_expense(db, id, user.id)
    if db.scalar(select(Payment.id).join(Installment).where(Installment.expense_id == id).limit(1)):
        raise HTTPException(409, "Gasto com histórico de pagamento não pode ser alterado")
    if db.scalar(select(SharedExpense.id).where(SharedExpense.expense_id == id)):
        raise HTTPException(409, "Gasto vinculado a uma divisão não pode ser alterado")
    card = validate_links(db, data, user.id)
    was_fixed = item.is_fixed
    for key, value in data.model_dump(exclude={"division"}).items():
        setattr(item, key, value)
    # Recria as parcelas somente quando não existe histórico financeiro.
    item.installments.clear()
    db.flush()
    set_installments(item, data, card)
    if was_fixed != data.is_fixed:
        update_fixed_series(db, item, data.is_fixed, card)
    audit(db, user.id, "update", "expense", id)
    commit(db)
    return item


@router.patch("/expenses/{id}/fixed", response_model=ExpenseOut)
def set_expense_fixed(id: str, data: FixedExpenseUpdate, db: Db, user: CurrentUser):
    item = editable_expense(db, id, user.id)
    if item.is_fixed != data.is_fixed:
        card = owned(db, Card, item.card_id, user.id) if item.card_id else None
        update_fixed_series(db, item, data.is_fixed, card)
        audit(db, user.id, "update", "expense", id)
        commit(db)
    return item


@router.delete("/expenses/{id}", status_code=204)
def cancel_expense(id: str, db: Db, user: CurrentUser):
    item = editable_expense(db, id, user.id)
    if any(p.paid_cents for p in item.installments):
        raise HTTPException(409, "Estorne os pagamentos antes de cancelar")
    if db.scalar(select(SharedExpense.id).where(SharedExpense.expense_id == id)):
        raise HTTPException(409, "Gasto vinculado a uma divisão não pode ser cancelado")
    item.cancelled_at = now()
    audit(db, user.id, "cancel", "expense", id)
    commit(db)


class PaymentOut(Output):
    id: str
    amount_cents: int
    paid_at: date
    reversed_at: datetime | None


def owned_installment(db, id, user_id, lock=False):
    if lock:
        expense_id = db.scalar(select(Installment.expense_id).join(Expense).where(
            Installment.id == id, Expense.user_id == user_id, Expense.cancelled_at.is_(None)))
        if not expense_id:
            raise HTTPException(404, "Parcela não encontrada")
        owned(db, Expense, expense_id, user_id, lock=True)
    query = select(Installment).join(Expense).where(Installment.id == id, Expense.user_id == user_id,
                                                    Expense.cancelled_at.is_(None))
    if lock:
        query = query.with_for_update(of=Installment)
    part = db.scalar(query)
    if not part:
        raise HTTPException(404, "Parcela não encontrada")
    return part


@router.get("/installments/{id}/payments", response_model=list[PaymentOut])
def payment_history(id: str, db: Db, user: CurrentUser):
    owned_installment(db, id, user.id)
    return db.scalars(select(Payment).where(Payment.installment_id == id, Payment.user_id == user.id)
                      .order_by(Payment.created_at)).all()


@router.post("/installments/{id}/payments", response_model=InstallmentOut, status_code=201)
def pay_installment(id: str, data: PaymentCreate, db: Db, user: CurrentUser, idempotency_key: Key = None):
    part = owned_installment(db, id, user.id, lock=True)
    if idempotency_key:
        previous = db.scalar(select(Payment).where(Payment.user_id == user.id, Payment.request_key == idempotency_key))
        if previous:
            if (previous.installment_id, previous.amount_cents, previous.paid_at) != (id, data.amount_cents, data.paid_at):
                raise HTTPException(409, "Chave de idempotência usada com outros dados")
            return part
    if data.amount_cents > part.amount_cents - part.paid_cents:
        raise HTTPException(409, "Pagamento acima do saldo da parcela")
    part.paid_cents += data.amount_cents
    payment = Payment(user_id=user.id, installment_id=id, amount_cents=data.amount_cents,
                      paid_at=data.paid_at, request_key=idempotency_key)
    db.add(payment)
    db.flush()
    audit(db, user.id, "create", "payment", payment.id)
    commit(db)
    return part


@router.post("/payments/{id}/reversal", response_model=PaymentOut)
def reverse_payment(id: str, db: Db, user: CurrentUser):
    payment = owned(db, Payment, id, user.id)
    part = owned_installment(db, payment.installment_id, user.id, lock=True)
    db.refresh(payment)
    if payment.reversed_at:
        raise HTTPException(409, "Pagamento já estornado")
    part.paid_cents -= payment.amount_cents
    payment.reversed_at = now()
    audit(db, user.id, "reverse", "payment", id)
    commit(db)
    return payment


@router.get("/audit")
def audit_history(db: Db, user: CurrentUser):
    from app.models import AuditEvent
    events = db.scalars(select(AuditEvent).where(AuditEvent.user_id == user.id)
                        .order_by(AuditEvent.occurred_at.desc()).limit(200)).all()
    return [{"id": e.id, "action": e.action, "entity_type": e.entity_type,
             "entity_id": e.entity_id, "occurred_at": e.occurred_at} for e in events]
