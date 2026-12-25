"""Diet and allergen rules. Pure functions: no database, no LLM."""

import re

from .errors import TwiggyError
from .models import Cart, Dish, User

TRACKED_ALLERGENS = {"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"}

_ALIASES = {
    "dairy": "milk lactose cheese paneer butter ghee cream curd yogurt yoghurt casein",
    "gluten": "wheat maida atta coeliac celiac",
    "soy": "soya soybean soyabean tofu",
    "peanut": "groundnut moongphali mungfali",
    "tree_nut": "treenut almond cashew walnut pistachio pista kaju badam hazelnut pecan",
    "egg": "anda",
    "shellfish": "prawn shrimp crab lobster crustacean",
}
_LOOKUP = {word: tag for tag, words in _ALIASES.items() for word in words.split()}

_DIETS = {
    "veg": "veg", "vegetarian": "veg",
    "jain": "jain",
    "eggetarian": "eggetarian", "egg": "eggetarian", "eggitarian": "eggetarian",
    "nonveg": "nonveg", "nonvegetarian": "nonveg",
}  # fmt: skip


def normalize_diet(value: str) -> str:
    diet = _DIETS.get(re.sub(r"[^a-z]", "", value.lower()))
    if not diet:
        raise TwiggyError("INVALID_DIET", "diet must be one of: veg, jain, eggetarian, nonveg.")
    return diet


def normalize_allergens(values: list[str] | None) -> list[str]:
    """Map everyday words to dataset tags. Unknown allergens are kept so we can warn about them."""
    found: set[str] = set()
    for raw in values or []:
        word = re.sub(r"[^a-z]+", "_", raw.lower()).strip("_")
        word = re.sub(r"_?(allergy|allergic|free|products?)$", "", word)
        if not word or word in {"none", "no"}:
            continue
        singular = word if word in TRACKED_ALLERGENS or word in _LOOKUP else word.removesuffix("s")
        if singular in {"nut", "dry_fruit"}:  # ambiguous, so avoid both kinds
            found |= {"peanut", "tree_nut"}
        elif singular in TRACKED_ALLERGENS:
            found.add(singular)
        else:
            found.add(_LOOKUP.get(singular, singular)[:40])
    return sorted(found)


def untracked(allergens: list[str]) -> list[str]:
    return [a for a in allergens if a not in TRACKED_ALLERGENS]


def block_reason(user: User, dish: Dish, avoid: list[str] = (), veg_only: bool = False):
    """Why this user must not get this dish, as (code, sentence), or None when it is allowed."""
    clash = sorted(set(dish.allergens) & (set(user.allergens) | set(avoid)))
    if clash:
        return "ALLERGEN_BLOCKED", f"{dish.name} contains {', '.join(clash)}."
    if user.diet == "jain" and not (dish.veg_type == "veg" and dish.jain_friendly):
        return "DIET_BLOCKED", f"{dish.name} is not Jain-friendly."
    if (user.diet == "veg" or veg_only) and dish.veg_type != "veg":
        return "DIET_BLOCKED", f"{dish.name} is {dish.veg_type}, not vegetarian."
    if user.diet == "eggetarian" and dish.veg_type == "nonveg":
        return "DIET_BLOCKED", f"{dish.name} is non-vegetarian."
    return None


def check_dish(user: User, cart: Cart, dish: Dish) -> None:
    reason = block_reason(user, dish, cart.avoid_allergens, cart.veg_only)
    if reason:
        code, sentence = reason
        raise TwiggyError(
            code,
            f"{sentence} It cannot be ordered with this user's limits, and there is no override. "
            "Offer a different dish.",
            dish_id=dish.id,
        )
