from fastapi import HTTPException
from sqlalchemy import select

from app.models import AuditEvent


def owned(db, model, id: str, user_id: str, lock: bool = False):
    query = select(model).where(model.id == id, model.user_id == user_id)
    if lock:
        query = query.with_for_update()
    item = db.scalar(query)
    if not item:
        raise HTTPException(404, "Registro não encontrado")
    return item


def audit(db, user_id: str, action: str, entity: str, id: str):
    db.add(AuditEvent(user_id=user_id, action=action, entity_type=entity, entity_id=id))
