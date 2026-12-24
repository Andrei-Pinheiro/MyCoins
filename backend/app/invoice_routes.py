import hashlib
import json
from datetime import date
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth import CurrentUser, Db
from app.calculations import add_months
from app.finance_routes import Key
from app.models import Card, Expense, Installment, InvoicePayment, Payment, new_id
from app.ownership import audit, owned
from app.salary_routes import parse_month

router = APIRouter(prefix="/v1/cards")
MAX_RECEIPT = 5 * 1024 * 1024


async def read_receipt(file: UploadFile | None):
    if not file or not file.filename:
        return None, None
    content = await file.read(MAX_RECEIPT + 1)
    await file.close()
    if len(content) > MAX_RECEIPT:
        raise HTTPException(422, "O comprovante deve ter até 5 MB")
    if content.startswith(b"%PDF-") and b"%%EOF" in content[-1024:]:
        return content, "application/pdf"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return content, "image/png"
    if content.startswith(b"\xff\xd8\xff") and content.endswith(b"\xff\xd9"):
        return content, "image/jpeg"
    raise HTTPException(422, "Envie um comprovante PDF, PNG ou JPEG válido")


@router.post("/{id}/invoice/payments", status_code=201)
async def pay_invoice(id: str, db: Db, user: CurrentUser, month: Annotated[str, Form()],
                      paid_at: Annotated[date, Form()], expected_cents: Annotated[int, Form(gt=0)],
                      receipt: Annotated[UploadFile | None, File()] = None,
                      idempotency_key: Key = None):
    first = parse_month(month)
    end = add_months(first, 1, 1)
    content, mime = await read_receipt(receipt)
    digest = hashlib.sha256(json.dumps([id, month, str(paid_at), expected_cents, hashlib.sha256(content or b"").hexdigest()]).encode()).hexdigest()
    card = db.scalar(select(Card).where(Card.id == id, Card.user_id == user.id).with_for_update(key_share=True))
    if not card:
        raise HTTPException(404, "Cartão não encontrado")
    if idempotency_key:
        previous = db.scalar(select(InvoicePayment).where(InvoicePayment.user_id == user.id,
                                                         InvoicePayment.request_key == idempotency_key))
        if previous:
            if previous.request_hash != digest:
                raise HTTPException(409, "Chave de idempotência usada com outros dados")
            return {"id": previous.id, "amount_cents": previous.amount_cents}
    # Mesma ordem de bloqueio do pagamento individual, evitando pagamentos simultâneos.
    expenses = db.scalars(select(Expense).where(Expense.user_id == user.id, Expense.card_id == id,
        Expense.cancelled_at.is_(None)).order_by(Expense.id).with_for_update()).all()
    ids = [expense.id for expense in expenses]
    parts = db.scalars(select(Installment).where(Installment.expense_id.in_(ids),
        Installment.due_date >= first, Installment.due_date < end,
        Installment.paid_cents < Installment.amount_cents).order_by(Installment.id).with_for_update()).all()
    total = sum(part.amount_cents - part.paid_cents for part in parts)
    if not total:
        raise HTTPException(409, "Esta fatura não possui saldo em aberto")
    if total != expected_cents:
        raise HTTPException(409, "O saldo da fatura mudou. Consulte a fatura novamente antes de confirmar.")
    payment = InvoicePayment(id=new_id(), user_id=user.id, card_id=id, month=first, paid_at=paid_at,
        amount_cents=total, receipt=content, receipt_type=mime, request_key=idempotency_key, request_hash=digest)
    db.add(payment)
    db.flush()
    for part in parts:
        amount = part.amount_cents - part.paid_cents
        part.paid_cents = part.amount_cents
        db.add(Payment(user_id=user.id, installment_id=part.id, invoice_payment_id=payment.id,
                       amount_cents=amount, paid_at=paid_at))
    audit(db, user.id, "create", "invoice_payment", payment.id)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Conflito ao registrar pagamento da fatura") from None
    return {"id": payment.id, "amount_cents": total}


@router.get("/{id}/invoice/payments")
def invoice_payments(id: str, month: str, db: Db, user: CurrentUser):
    owned(db, Card, id, user.id)
    first = parse_month(month)
    items = db.execute(select(InvoicePayment, InvoicePayment.receipt.is_not(None)).where(
        InvoicePayment.user_id == user.id, InvoicePayment.card_id == id, InvoicePayment.month == first
    ).order_by(InvoicePayment.created_at.desc())).all()
    return [{"id": p.id, "amount_cents": p.amount_cents, "paid_at": p.paid_at, "has_receipt": receipt}
            for p, receipt in items]


@router.get("/{id}/invoice/payments/{payment_id}/receipt")
def receipt_file(id: str, payment_id: str, db: Db, user: CurrentUser):
    owned(db, Card, id, user.id)
    payment = owned(db, InvoicePayment, payment_id, user.id)
    if payment.card_id != id or not payment.receipt:
        raise HTTPException(404, "Comprovante não encontrado")
    extension = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}[payment.receipt_type]
    return Response(payment.receipt, media_type=payment.receipt_type, headers={
        "Content-Disposition": f'attachment; filename="comprovante-{payment.id}.{extension}"',
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"})
