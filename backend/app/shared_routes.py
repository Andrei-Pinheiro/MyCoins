from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.auth import CurrentUser, Db
from app.finance_routes import commit, set_archive
from app.models import Contact, Expense, Settlement, Share, SharedExpense, new_id, now
from app.ownership import audit, owned
from app.schemas import CategoryCreate

router = APIRouter(prefix="/v1")


class Participant(BaseModel):
    contact_id: str | None = None
    amount_cents: int | None = Field(default=None, gt=0, strict=True)
    percentage_bps: int | None = Field(default=None, gt=0, le=10000, strict=True)


class SharedCreate(BaseModel):
    description: str = Field(min_length=1, max_length=100, pattern=r"\S")
    expense_date: date
    total_cents: int = Field(gt=0, le=1_000_000_000_000, strict=True)
    payer_id: str | None = None
    expense_id: str | None = None
    mode: Literal["equal", "fixed", "percent"]
    participants: list[Participant] = Field(min_length=1, max_length=100)


class SettlementCreate(BaseModel):
    contact_id: str | None = None
    amount_cents: int = Field(gt=0, le=1_000_000_000_000, strict=True)
    settled_at: date


def calculate_shares(total, mode, participants):
    if total < len(participants):
        raise HTTPException(422, "Cada cota precisa ter pelo menos um centavo")
    if mode == "equal":
        base, rest = divmod(total, len(participants))
        amounts = [base + (i < rest) for i in range(len(participants))]
    elif mode == "fixed":
        amounts = [p.amount_cents or 0 for p in participants]
        if min(amounts) <= 0 or sum(amounts) != total:
            raise HTTPException(422, "A soma das cotas deve ser igual ao total")
    else:
        percentages = [p.percentage_bps or 0 for p in participants]
        if min(percentages) <= 0 or sum(percentages) != 10000:
            raise HTTPException(422, "Os percentuais devem somar 100%")
        amounts = [total * p // 10000 for p in percentages]
        order = sorted(range(len(amounts)), key=lambda i: (-(total * percentages[i] % 10000), i))
        for i in order[:total - sum(amounts)]:
            amounts[i] += 1
        if min(amounts) <= 0:
            raise HTTPException(422, "Cada cota precisa ter pelo menos um centavo")
    return amounts


def shared_output(item):
    return {"id": item.id, "description": item.description, "expense_date": item.expense_date,
            "total_cents": item.total_cents, "payer_id": item.payer_id, "expense_id": item.expense_id,
            "mode": item.mode, "shares": [
                {"id": s.id, "contact_id": s.contact_id, "amount_cents": s.amount_cents,
                 "settlements": [{"id": t.id, "amount_cents": t.amount_cents, "settled_at": t.settled_at, "reversed_at": t.reversed_at}
                                 for t in s.settlements]} for s in item.shares]}


@router.get("/contacts")
def contacts(db: Db, user: CurrentUser):
    return [{"id": c.id, "name": c.name, "archived_at": c.archived_at} for c in db.scalars(select(Contact).where(Contact.user_id == user.id)).all()]


@router.post("/contacts", status_code=201)
def add_contact(data: CategoryCreate, db: Db, user: CurrentUser):
    item = Contact(user_id=user.id, name=data.name.strip())
    db.add(item)
    db.flush()
    audit(db, user.id, "create", "contact", item.id)
    commit(db)
    return {"id": item.id, "name": item.name}


@router.put("/contacts/{id}")
def edit_contact(id: str, data: CategoryCreate, db: Db, user: CurrentUser):
    item = owned(db, Contact, id, user.id)
    item.name = data.name.strip()
    audit(db, user.id, "update", "contact", id)
    commit(db)
    return {"id": item.id, "name": item.name, "archived_at": item.archived_at}


@router.delete("/contacts/{id}", status_code=204)
def archive_contact(id: str, db: Db, user: CurrentUser):
    set_archive(db, user, Contact, id, "contact", True)


@router.post("/contacts/{id}/restore")
def restore_contact(id: str, db: Db, user: CurrentUser):
    item = set_archive(db, user, Contact, id, "contact", False)
    return {"id": item.id, "name": item.name, "archived_at": item.archived_at}


@router.get("/shared-expenses")
def shared_expenses(db: Db, user: CurrentUser):
    items = db.scalars(select(SharedExpense).where(SharedExpense.user_id == user.id)
                       .options(selectinload(SharedExpense.shares).selectinload(Share.settlements))
                       .order_by(SharedExpense.expense_date.desc())).all()
    return [shared_output(item) for item in items]


@router.post("/shared-expenses/preview")
def preview(data: SharedCreate, user: CurrentUser):
    return {"amounts_cents": calculate_shares(data.total_cents, data.mode, data.participants)}


@router.post("/shared-expenses", status_code=201)
def add_shared(data: SharedCreate, db: Db, user: CurrentUser):
    item = create_shared(data, db, user.id)
    commit(db, "Gasto já vinculado a uma divisão")
    return shared_output(item)


def create_shared(data: SharedCreate, db, user_id):
    ids = [p.contact_id for p in data.participants]
    if len(set(ids)) != len(ids) or data.payer_id not in ids:
        raise HTTPException(422, "Inclua o pagador e participantes únicos")
    for id in ids:
        if id is not None:
            if owned(db, Contact, id, user_id).archived_at:
                raise HTTPException(409, "Contato arquivado")
    if data.expense_id:
        expense = owned(db, Expense, data.expense_id, user_id, lock=True)
        if expense.cancelled_at or data.payer_id is not None or expense.total_cents != data.total_cents:
            raise HTTPException(422, "O gasto vinculado deve ter o mesmo total e ser pago por você")
        if db.scalar(select(SharedExpense.id).where(SharedExpense.expense_id == data.expense_id)):
            raise HTTPException(409, "Gasto já vinculado a uma divisão")
    amounts = calculate_shares(data.total_cents, data.mode, data.participants)
    item = SharedExpense(id=new_id(), user_id=user_id, description=data.description.strip(), expense_date=data.expense_date,
                         total_cents=data.total_cents, payer_id=data.payer_id, expense_id=data.expense_id, mode=data.mode)
    item.shares = [Share(contact_id=id, position=i, amount_cents=amount) for i, (id, amount) in enumerate(zip(ids, amounts))]
    db.add(item)
    db.flush()
    audit(db, user_id, "create", "shared_expense", item.id)
    return item


def create_inline_division(data, expense, db, user_id):
    division = data.division
    participants = []
    for person in division.participants:
        contact_id = person.contact_id
        if person.new_contact_name:
            contact_id = new_id()
            db.add(Contact(id=contact_id, user_id=user_id, name=person.new_contact_name.strip()))
            audit(db, user_id, "create", "contact", contact_id)
        participants.append(Participant(contact_id=contact_id, amount_cents=person.amount_cents,
                                        percentage_bps=person.percentage_bps))
    if not any(p.contact_id is None for p in participants):
        raise HTTPException(422, "Inclua você na divisão do gasto pago por você")
    shared = SharedCreate(description=data.description, expense_date=data.purchase_date, total_cents=data.total_cents,
                          payer_id=None, expense_id=expense.id, mode=division.mode, participants=participants)
    create_shared(shared, db, user_id)


@router.post("/shared-expenses/{id}/settlements", status_code=201)
def settle(id: str, data: SettlementCreate, db: Db, user: CurrentUser):
    item = owned(db, SharedExpense, id, user.id, lock=True)
    if data.contact_id == item.payer_id:
        raise HTTPException(422, "O pagador não possui dívida nesta divisão")
    share = next((s for s in item.shares if s.contact_id == data.contact_id), None)
    if not share:
        raise HTTPException(404, "Cota não encontrada")
    paid = sum(s.amount_cents for s in share.settlements if not s.reversed_at)
    if data.amount_cents > share.amount_cents - paid:
        raise HTTPException(409, "Acerto acima do saldo")
    settlement = Settlement(user_id=user.id, share_id=share.id, amount_cents=data.amount_cents, settled_at=data.settled_at)
    db.add(settlement)
    db.flush()
    audit(db, user.id, "create", "settlement", settlement.id)
    commit(db)
    return {"id": settlement.id, "amount_cents": settlement.amount_cents}


@router.post("/settlements/{id}/reversal")
def reverse_settlement(id: str, db: Db, user: CurrentUser):
    item = owned(db, Settlement, id, user.id)
    share = db.get(Share, item.share_id)
    owned(db, SharedExpense, share.shared_id, user.id, lock=True)
    db.refresh(item)
    if item.reversed_at:
        raise HTTPException(409, "Acerto já estornado")
    item.reversed_at = now()
    audit(db, user.id, "reverse", "settlement", id)
    commit(db)
    return {"id": item.id, "reversed_at": item.reversed_at}
