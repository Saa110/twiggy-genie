"""Create tables and load the dataset. Safe to run again: python -m app.seed"""

import json

from sqlalchemy import func, select

from .config import ROOT
from .db import engine, transaction
from .models import Base, Dish, LLMSpend, Restaurant, User
from .users import create_user

# Public on purpose: the README lists them for reviewers. They guard nothing of value.
DEMO_PASSWORD = "twiggy-demo"
DEMO_LOGINS = [
    {"email": "veg@twiggy.example", "name": "Veg demo", "diet": "veg", "city": "Bengaluru",
     "allergens": ["peanut"], "budget": 500},
    {"email": "nonveg@twiggy.example", "name": "Non-veg demo", "diet": "nonveg", "city": "Mumbai",
     "allergens": [], "budget": 800},
]  # fmt: skip


def seed() -> None:
    Base.metadata.create_all(engine)
    restaurants = json.loads((ROOT / "data/restaurants.json").read_text())
    dishes = json.loads((ROOT / "data/dishes.json").read_text())
    with transaction() as db:
        if not db.get(LLMSpend, 1):
            db.add(LLMSpend(id=1, usd=0.0))
        if db.scalar(select(func.count()).select_from(Restaurant)) == 0:
            db.add_all(Restaurant(**r) for r in restaurants)
            db.flush()
            db.add_all(Dish(**d) for d in dishes)
        for login in DEMO_LOGINS:
            if not db.scalar(select(User.id).where(User.email == login["email"])):
                create_user(db, password=DEMO_PASSWORD, **login)


if __name__ == "__main__":
    seed()
    print("Database ready.")
