import re
from datetime import date
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select

from app.auth import CurrentUser, Db
from app.finance_routes import commit
from app.models import SalaryHistory, new_id
from app.ownership import audit, owned

router = APIRouter(prefix="/v1/salary-history")
MAX_PDF = 5 * 1024 * 1024


def parse_month(value: str) -> date:
    if not re.fullmatch(r"\d{4}-\d{2}", value):
        raise HTTPException(422, "Informe um mês válido")
    try:
        return date.fromisoformat(value + "-01")
    except ValueError:
        raise HTTPException(422, "Informe um mês válido") from None


async def read_pdf(file: UploadFile | None):
    if not file:
        return None
    data = await file.read(MAX_PDF + 1)
    await file.close()
    if len(data) > MAX_PDF or not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
        raise HTTPException(422, "Envie um PDF válido de até 5 MB")
    return data


def output(item, has_document=None):
    return {"id": item.id, "month": item.month.strftime("%Y-%m"),
            "amount_cents": item.amount_cents, "has_document": item.document is not None if has_document is None else has_document}


@router.get("")
def list_history(db: Db, user: CurrentUser):
    return [output(item, has_document) for item, has_document in db.execute(
        select(SalaryHistory, SalaryHistory.document.is_not(None)).where(SalaryHistory.user_id == user.id)
        .order_by(SalaryHistory.month.desc())).all()]


@router.post("", status_code=201)
async def add_history(db: Db, user: CurrentUser, month: Annotated[str, Form()],
                      amount_cents: Annotated[int, Form(gt=0, le=1_000_000_000_000)],
                      document: Annotated[UploadFile | None, File()] = None):
    item = SalaryHistory(id=new_id(), user_id=user.id, month=parse_month(month), amount_cents=amount_cents, document=await read_pdf(document))
    db.add(item)
    audit(db, user.id, "create", "salary_history", item.id)
    commit(db, "Já existe uma folha para este mês")
    return output(item)


@router.put("/{id}")
async def edit_history(id: str, db: Db, user: CurrentUser, month: Annotated[str, Form()],
                       amount_cents: Annotated[int, Form(gt=0, le=1_000_000_000_000)],
                       document: Annotated[UploadFile | None, File()] = None):
    item = owned(db, SalaryHistory, id, user.id)
    item.month, item.amount_cents = parse_month(month), amount_cents
    if document:
        item.document = await read_pdf(document)
    audit(db, user.id, "update", "salary_history", id)
    commit(db, "Já existe uma folha para este mês")
    return output(item)


@router.get("/{id}/document")
def document(id: str, db: Db, user: CurrentUser):
    item = owned(db, SalaryHistory, id, user.id)
    if not item.document:
        raise HTTPException(404, "PDF não encontrado")
    return Response(item.document, media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="folha-{item.month:%Y-%m}.pdf"',
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox",
    })


@router.delete("/{id}", status_code=204)
def remove_history(id: str, db: Db, user: CurrentUser):
    item = owned(db, SalaryHistory, id, user.id)
    db.delete(item)
    audit(db, user.id, "delete", "salary_history", id)
    commit(db)
