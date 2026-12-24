from app.models import Category

DEFAULT_CATEGORIES = [
    ("Alimentação", "#16856d", "utensils"), ("Moradia", "#5866b3", "home"),
    ("Transporte", "#d69535", "car"), ("Lazer", "#ad6599", "sparkles"), ("Outros", "#84928b", "tag"),
]


def seed_categories(db, user_id: str):
    db.add_all(Category(user_id=user_id, name=name, color=color, icon=icon)
               for name, color, icon in DEFAULT_CATEGORIES)
