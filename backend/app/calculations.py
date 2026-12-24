from calendar import monthrange
from datetime import date

from app.models import Card


def add_months(day: date, offset: int, preferred_day: int | None = None) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + offset, 12)
    month += 1
    return date(year, month, min(preferred_day or day.day, monthrange(year, month)[1]))


def competence_month(purchase: date, number: int) -> date:
    return add_months(purchase.replace(day=1), number - 1, 1)


def schedule(total: int, count: int, purchase: date, card: Card | None) -> list[tuple[int, date]]:
    base, remainder = divmod(total, count)
    first = purchase
    due_day = purchase.day
    if card:
        closing = add_months(purchase, 0, card.closing_day)
        if purchase > closing:
            closing = add_months(purchase, 1, card.closing_day)
        first = add_months(closing, 0, card.due_day)
        if first <= closing:
            first = add_months(closing, 1, card.due_day)
        due_day = card.due_day
    return [(base + (1 if i < remainder else 0), add_months(first, i, due_day)) for i in range(count)]
