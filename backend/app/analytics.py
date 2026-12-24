from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from sqlalchemy import select

from app.auth import CurrentUser, Db
from app.ownership import owned
from app.calculations import add_months, competence_month
from app.finance_routes import ensure_fixed_series
from app.models import Card, Category, Expense, Income, Installment, SalaryHistory, SharedExpense
from app.salary_routes import parse_month

router = APIRouter(prefix="/v1")


@router.get("/cards/{id}/invoice")
def invoice(id: str, month: str, db: Db, user: CurrentUser):
    card = owned(db, Card, id, user.id)
    first = parse_month(month)
    end = add_months(first, 1, 1)
    rows = db.execute(select(Installment, Expense).join(Expense).where(
        Expense.user_id == user.id, Expense.card_id == id, Expense.cancelled_at.is_(None),
        Installment.due_date >= first, Installment.due_date < end
    ).order_by(Installment.due_date)).all()
    return {"card_id": card.id, "month": month, "total_cents": sum(p.amount_cents for p, _ in rows),
            "paid_cents": sum(p.paid_cents for p, _ in rows),
            "installments": [{"id": p.id, "expense_id": e.id, "description": e.description,
                              "number": p.number, "due_date": p.due_date, "amount_cents": p.amount_cents,
                              "paid_cents": p.paid_cents} for p, e in rows]}


@router.get("/alerts")
def alerts(db: Db, user: CurrentUser):
    today = datetime.now(ZoneInfo(user.timezone)).date()
    horizon = today + timedelta(days=3)
    result = []
    cards = db.scalars(select(Card).where(Card.user_id == user.id, Card.archived_at.is_(None))).all()
    for card in cards:
        for kind, day in (("closing", card.closing_day), ("due", card.due_day)):
            next_date = add_months(today, 0, day)
            if next_date < today:
                next_date = add_months(today, 1, day)
            if next_date <= horizon:
                result.append({"type": kind, "name": card.name, "date": next_date})
    parts = db.execute(select(Installment, Expense).join(Expense).where(
        Expense.user_id == user.id, Expense.cancelled_at.is_(None),
        Installment.paid_cents < Installment.amount_cents, Installment.due_date <= horizon
    ).order_by(Installment.due_date).limit(20)).all()
    for part, expense in parts:
        result.append({"type": "installment", "name": expense.description, "date": part.due_date,
                       "expense_id": expense.id, "number": part.number,
                       "amount_cents": part.amount_cents - part.paid_cents})
    return sorted(result, key=lambda item: item["date"])


@router.get("/metrics")
def metrics(month: str, db: Db, user: CurrentUser):
    selected = parse_month(month)
    first = add_months(selected, -5, 1)
    end = add_months(selected, 1, 1)
    ensure_fixed_series(db, user.id, selected)
    rows = db.execute(select(Installment, Expense).join(Expense).where(
        Expense.user_id == user.id, Expense.cancelled_at.is_(None),
        Expense.purchase_date >= add_months(first, -359, 1), Expense.purchase_date < end)).all()
    incomes = db.scalars(select(Income).where(Income.user_id == user.id, Income.cancelled_at.is_(None), Income.income_date < end)).all()
    categories = {c.id: c for c in db.scalars(select(Category).where(Category.user_id == user.id)).all()}
    cards = {c.id: c for c in db.scalars(select(Card).where(Card.user_id == user.id)).all()}
    shared = db.scalars(select(SharedExpense).where(SharedExpense.user_id == user.id,
        SharedExpense.payer_id.is_(None), SharedExpense.expense_id.is_(None),
        SharedExpense.expense_date >= first, SharedExpense.expense_date < end)).all()
    series = {}
    for i in range(6):
        key = add_months(first, i, 1).strftime("%Y-%m")
        series[key] = {"month": key, "income": 0, "spending": 0, "paid": 0}
    for income in incomes:
        key = income.income_date.strftime("%Y-%m")
        if key in series:
            series[key]["income"] += income.amount_cents
    category_totals, card_totals = defaultdict(int), defaultdict(int)
    category_six, card_six = defaultdict(int), defaultdict(int)
    for part, expense in rows:
        key = competence_month(expense.purchase_date, part.number).strftime("%Y-%m")
        if key not in series:
            continue
        series[key]["spending"] += part.amount_cents
        series[key]["paid"] += part.paid_cents
        category_six[expense.category_id] += part.amount_cents
        card_six[expense.card_id] += part.amount_cents
        if key == month:
            category_totals[expense.category_id] += part.amount_cents
            card_totals[expense.card_id] += part.amount_cents
    for item in shared:
        key = item.expense_date.strftime("%Y-%m")
        series[key]["spending"] += item.total_cents
        series[key]["paid"] += item.total_cents
        category_six[None] += item.total_cents
        card_six[None] += item.total_cents
        if key == month:
            category_totals[None] += item.total_cents
            card_totals[None] += item.total_cents
    salary_months = defaultdict(int)
    current_month = datetime.now(ZoneInfo(user.timezone)).date().replace(day=1)
    cutoff = min(selected, current_month)
    for income in incomes:
        if income.type == "salary" and income.income_date.replace(day=1) <= cutoff:
            salary_months[income.income_date.strftime("%Y-%m")] += income.amount_cents
    history = db.scalars(select(SalaryHistory).where(SalaryHistory.user_id == user.id, SalaryHistory.month <= cutoff)).all()
    for entry in history:
        salary_months[entry.month.strftime("%Y-%m")] = entry.amount_cents
    average = (sum(salary_months.values()) + len(salary_months) // 2) // len(salary_months) if salary_months else None
    for key, point in series.items():
        values = [value for salary_month, value in salary_months.items() if salary_month <= key]
        point["salary"] = salary_months.get(key, 0)
        point["salary_average"] = (sum(values) + len(values) // 2) // len(values) if values else 0
    current = series[month]
    balance = current["income"] - current["spending"]
    has_salary = any(i.type == "salary" and i.income_date.replace(day=1) == selected for i in incomes)
    salary_forecast = average if selected > current_month and not has_salary and average is not None else 0
    return {
        "month": month, **current, "balance": balance, "unpaid": current["spending"] - current["paid"],
        "salary_forecast": salary_forecast, "projected_balance": balance + salary_forecast,
        "salary_average": average, "salary_months": len(salary_months),
        "spending_average": round(sum(p["spending"] for p in series.values()) / 6),
        "savings_rate": round((balance + salary_forecast) / (current["income"] + salary_forecast) * 100, 1)
                        if current["income"] + salary_forecast else None,
        "salary_commitment": round(current["spending"] / average * 100, 1) if average else None,
        "series": list(series.values()),
        "categories": [{"id": id, "name": categories[id].name if id in categories else "Divisões",
                        "color": categories[id].color if id in categories else "#ad6599", "amount": amount}
                       for id, amount in sorted(category_totals.items(), key=lambda x: -x[1])],
        "cards": [{"id": id, "name": cards[id].name if id in cards else "Sem cartão", "amount": amount}
                  for id, amount in sorted(card_totals.items(), key=lambda x: -x[1])],
        "category_averages": [{"id": id, "name": categories[id].name if id in categories else "Divisões",
                               "amount": (amount + 3) // 6}
                              for id, amount in sorted(category_six.items(), key=lambda x: -x[1])],
        "card_averages": [{"id": id, "name": cards[id].name if id in cards else "Sem cartão",
                           "amount": (amount + 3) // 6}
                          for id, amount in sorted(card_six.items(), key=lambda x: -x[1])],
    }
