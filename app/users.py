from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .errors import TwiggyError
from .geo import CITY_CENTRES, normalize_city
from .guardrails import normalize_allergens, normalize_diet
from .models import Cart, User, now
from .security import LIFETIME, hash_password, issue_token, new_id, verify_password

MAX_TEST_USERS_PER_HOUR = 1000


def require_city(value: str) -> str:
    city = normalize_city(value)
    if not city:
        raise TwiggyError("INVALID_CITY", f"city must be one of: {', '.join(CITY_CENTRES)}.")
    return city


def create_user(
    db: Session, *, diet: str, city: str, allergens: list[str] | None = None,
    budget: int | None = None, address: str = "", name: str = "", email: str | None = None,
    password: str | None = None, is_test: bool = False,
) -> User:  # fmt: skip
    city = require_city(city)
    if email:
        email = email.strip().lower()
        if db.scalar(select(User.id).where(User.email == email)):
            raise TwiggyError("EMAIL_TAKEN", "That email already has an account.", 409)
    lat, lng = CITY_CENTRES[city]
    user = User(
        id=new_id(), email=email, password_hash=hash_password(password) if password else None,
        name=name.strip(), diet=normalize_diet(diet), allergens=normalize_allergens(allergens),
        budget=budget, city=city, address=address.strip() or f"City centre, {city}",
        lat=lat, lng=lng, is_test=is_test,
    )  # fmt: skip
    db.add(user)
    db.flush()
    db.add(Cart(user_id=user.id, avoid_allergens=[], veg_only=False, items=[]))
    db.flush()
    return user


def create_test_user(db: Session, **profile) -> str:
    """A throwaway user for automated tests. Returns its bearer token."""
    recent = db.scalar(
        select(func.count()).select_from(User)
        .where(User.is_test, User.created_at > now() - timedelta(hours=1))
    )  # fmt: skip
    if recent >= MAX_TEST_USERS_PER_HOUR:
        raise TwiggyError("RATE_LIMITED", "Too many test users this hour. Try later.", 429)
    expired = now() - LIFETIME["eval"] - timedelta(days=1)
    db.execute(delete(User).where(User.is_test, User.created_at < expired))
    user = create_user(db, is_test=True, name="Test user", **profile)
    return issue_token(db, user.id, "eval")[0]


def login(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if not verify_password(user and user.password_hash, password):
        raise TwiggyError("BAD_LOGIN", "Email or password is wrong.", 401)
    return user


def update_profile(db: Session, user: User, changes: dict) -> User:
    if "city" in changes:
        user.city = require_city(changes["city"])
        user.lat, user.lng = CITY_CENTRES[user.city]
    if "diet" in changes:
        user.diet = normalize_diet(changes["diet"])
    if "allergens" in changes:
        user.allergens = normalize_allergens(changes["allergens"])
    if "budget" in changes:
        user.budget = changes["budget"]
    if "name" in changes:
        user.name = changes["name"].strip()
    if "address" in changes:
        user.address = changes["address"].strip() or f"City centre, {user.city}"
    db.flush()
    return user
