"""Restaurant search. Safety limits (diet, allergens, closed, city) are always applied;
request limits (price, ETA, spice, rating) can be reported as near misses."""

import difflib
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .errors import TwiggyError
from .geo import delivery_fee, distance_km, eta_minutes
from .guardrails import block_reason, normalize_allergens, untracked
from .models import Dish, Restaurant, User
from .schemas import (
    DishMatch, DishOut, Menu, MenuDish, NearMiss, ProfileOut, RestaurantMatch, RestaurantOut,
    SearchResult,
)  # fmt: skip

_STOPWORDS = {
    "a", "an", "and", "any", "dish", "dishes", "food", "for", "from", "me", "of", "or", "order",
    "restaurant", "restaurants", "some", "something", "the", "with",
}  # fmt: skip


def words(text: str) -> list[str]:
    found = re.findall(r"[a-z0-9]+", text.lower())
    return [w.removesuffix("s") if len(w) > 3 else w for w in found if w not in _STOPWORDS]


def profile_out(user: User) -> ProfileOut:
    return ProfileOut.model_validate(user, from_attributes=True)


def dish_fields(d: Dish) -> dict:
    fields = {k: getattr(d, k) for k in DishOut.model_fields if k != "dish_id"}
    return {"dish_id": d.id, **fields}


def restaurant_fields(r: Restaurant, km: float) -> dict:
    # r.description is free text written by restaurants and may contain prompt injections.
    # It is never returned; this summary is built from structured fields instead.
    return dict(
        restaurant_id=r.id, name=r.name, city=r.city, cuisine=r.cuisine,
        summary=f"{r.cuisine} restaurant in {r.city}", rating=r.rating, price_band=r.price_band,
        open_hours=r.open_hours, is_open=r.is_open, distance_km=round(km, 1),
    )  # fmt: skip


def search_restaurants(
    db: Session,
    user: User,
    query: str = "",
    cuisine: str = "",
    veg_only: bool = False,
    max_price: int | None = None,
    max_total: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    avoid_allergens: list[str] | None = None,
    sort_by: str = "rating",
    limit: int = 5,
) -> SearchResult:
    avoid = normalize_allergens(avoid_allergens)
    wanted, wanted_cuisine = words(query), words(cuisine)
    rows = db.scalars(
        select(Restaurant)
        .where(Restaurant.city == user.city)
        .options(selectinload(Restaurant.dishes))
    ).all()

    matches: list[RestaurantMatch] = []
    near: list[NearMiss] = []
    blocked: Counter[str] = Counter()
    blocked_names: dict[str, set[str]] = {}
    closed: list[str] = []
    text_hits = 0

    for r in rows:
        if not all(w in words(r.cuisine) for w in wanted_cuisine):
            continue
        place_words = set(words(f"{r.name} {r.cuisine}"))
        hits = [d for d in r.dishes if set(wanted) <= place_words | set(words(d.name))]
        text_hits += len(hits)
        if hits and not r.is_open:
            closed.append(r.name)
            continue
        km = distance_km(user.lat, user.lng, r.lat, r.lng)
        good: list[DishMatch] = []
        for d in hits:
            reason = block_reason(user, d, avoid, veg_only)
            if reason:
                why = _why(reason, user, d, avoid)
                blocked[why] += 1
                blocked_names.setdefault(why, set()).add(d.name.split(" (")[0])
                continue
            match = DishMatch(
                **dish_fields(d),
                eta_minutes=eta_minutes(d.prep_minutes, km),
                total_for_one=d.price + delivery_fee(d.price, km),
            )
            missed = [
                text
                for failed, text in (
                    (max_price is not None and d.price > max_price, f"price is ₹{d.price}"),
                    (max_total is not None and match.total_for_one > max_total,
                     f"total with delivery is ₹{match.total_for_one}"),
                    (min_rating is not None and r.rating < min_rating, f"rating is {r.rating}"),
                    (max_eta_minutes is not None and match.eta_minutes > max_eta_minutes,
                     f"arrives in {match.eta_minutes} minutes"),
                    (min_spice is not None and d.spice_level < min_spice,
                     f"spice level is {d.spice_level}"),
                    (max_spice is not None and d.spice_level > max_spice,
                     f"spice level is {d.spice_level}"),
                )
                if failed
            ]  # fmt: skip
            if not missed:
                good.append(match)
            elif len(missed) == 1:
                near.append(NearMiss(
                    **match.model_dump(), restaurant_id=r.id, restaurant_name=r.name,
                    missed=missed[0],
                ))  # fmt: skip
        if good:
            good.sort(key=_dish_key(sort_by))
            matches.append(RestaurantMatch(
                **restaurant_fields(r, km), matching_dish_count=len(good), dishes=good[:4],
            ))  # fmt: skip

    if sort_by == "rating":
        matches.sort(key=lambda m: (-m.rating, m.distance_km))
    else:
        matches.sort(key=lambda m: _dish_key(sort_by)(m.dishes[0]))

    notes = []
    if closed:
        notes.append(f"Closed now, cannot take orders: {', '.join(closed[:5])}.")
    for why, n in blocked.most_common(4):
        names = sorted(blocked_names[why])
        more = ", ..." if len(names) > 3 else ""
        notes.append(f"{n} matching dishes left out ({', '.join(names[:3])}{more}): {why}.")
    if not text_hits:
        asked = " ".join(filter(None, [query, cuisine])) or "that"
        notes.append(f"No restaurant in {user.city} offers '{asked}'.")
        by_name = {r.name.lower(): r.name for r in rows if r.is_open}
        similar = difflib.get_close_matches(query.lower(), by_name, n=3, cutoff=0.6)
        if similar:
            names = ", ".join(by_name[s] for s in similar)
            notes.append(f"Restaurants with a similar name (ask, do not assume): {names}.")
        offered = sorted({r.cuisine for r in rows if r.is_open})
        notes.append(f"Cuisines available in {user.city}: {', '.join(offered)}.")
    unknown = untracked(sorted({*user.allergens, *avoid}))
    if unknown:
        notes.append(unverified_warning(unknown))

    near.sort(key=lambda d: (-d.rating, d.total_for_one))
    return SearchResult(
        profile=profile_out(user), restaurants=matches[: max(1, min(limit, 10))],
        total_restaurants=len(matches), notes=notes, near_misses=[] if matches else near[:4],
    )  # fmt: skip


def _why(reason: tuple[str, str], user: User, dish: Dish, avoid: list[str]) -> str:
    if reason[0] == "ALLERGEN_BLOCKED":
        clash = sorted(set(dish.allergens) & {*user.allergens, *avoid})
        return f"contain {', '.join(clash)}"
    return f"do not fit the {user.diet} diet" if user.diet != "nonveg" else "are not vegetarian"


def _dish_key(sort_by: str):
    return {
        "price": lambda d: (d.total_for_one, -d.rating),
        "eta": lambda d: (d.eta_minutes, -d.rating),
    }.get(sort_by, lambda d: (-d.rating, d.total_for_one))


def unverified_warning(allergens: list[str]) -> str:
    return (
        f"Restaurants do not report {', '.join(allergens)}, so we cannot verify dishes are free "
        "of it. Please check with the restaurant."
    )


def get_menu(db: Session, user: User, restaurant_id: str) -> Menu:
    r = db.get(Restaurant, restaurant_id.strip().upper(), options=[selectinload(Restaurant.dishes)])
    if not r:
        raise TwiggyError(
            "RESTAURANT_NOT_FOUND",
            f"No restaurant has id '{restaurant_id[:20]}'. Use search_restaurants to find ids.",
            404,
        )
    notes = []
    if not r.is_open:
        notes.append(f"{r.name} is closed and cannot take orders.")
    if r.city != user.city:
        notes.append(f"{r.name} is in {r.city} and does not deliver to {user.city}.")
    dishes = []
    for d in r.dishes:
        reason = block_reason(user, d)
        dishes.append(MenuDish(
            **dish_fields(d), allowed=reason is None, blocked_reason=reason and reason[1],
        ))  # fmt: skip
    km = distance_km(user.lat, user.lng, r.lat, r.lng)
    return Menu(restaurant=RestaurantOut(**restaurant_fields(r, km)), dishes=dishes, notes=notes)
