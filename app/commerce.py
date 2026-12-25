"""Carts, confirmations and orders. Every rule that must hold for any client is enforced here."""

import hashlib
import json
import math
import secrets
from datetime import datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, selectinload

from .config import ORDER_TIMELINE, RULES
from .errors import TwiggyError
from .geo import delivery_fee, distance_km, eta_minutes
from .guardrails import block_reason, check_dish, normalize_allergens, untracked
from .models import Cart, CartItem, Confirmation, Dish, Order, OrderItem, Restaurant, User, now
from .schemas import CartLine, CartOut, OrderLine, OrderOut, Preview, TimelineStep
from .search import unverified_warning
from .security import sha256

# ---------- cart ----------


def load_cart(db: Session, user: User) -> Cart:
    """The user's cart, row-locked on Postgres so parallel tool calls cannot interleave."""
    query = (
        select(Cart)
        .where(Cart.user_id == user.id)
        .options(
            selectinload(Cart.items).selectinload(CartItem.dish).selectinload(Dish.restaurant)
        )
        .with_for_update()
    )
    cart = db.scalar(query)
    if not cart:
        cart = Cart(user_id=user.id, avoid_allergens=[], veg_only=False, items=[])
        db.add(cart)
        db.flush()
    return cart


def cart_restaurant(cart: Cart) -> Restaurant | None:
    return cart.items[0].dish.restaurant if cart.items else None


def view_cart(db: Session, user: User) -> CartOut:
    return cart_out(user, load_cart(db, user))


def cart_out(user: User, cart: Cart) -> CartOut:
    r = cart_restaurant(cart)
    subtotal = sum(i.dish.price * i.quantity for i in cart.items)
    fee, eta, warnings = 0, None, []
    if r:
        km = distance_km(user.lat, user.lng, r.lat, r.lng)
        fee = delivery_fee(subtotal, km)
        eta = eta_minutes(max(i.dish.prep_minutes for i in cart.items), km)
        if not r.is_open:
            warnings.append(f"{r.name} is now closed.")
        for i in cart.items:
            reason = block_reason(user, i.dish, cart.avoid_allergens, cart.veg_only)
            if reason:
                warnings.append(f"{reason[1]} Remove it before ordering.")
        unknown = untracked(sorted({*user.allergens, *cart.avoid_allergens}))
        if unknown:
            warnings.append(unverified_warning(unknown))
    total = subtotal + fee
    if user.budget and total > user.budget:
        warnings.append(f"Total ₹{total} is over the ₹{user.budget} budget in the profile.")
    if total > RULES.high_value_above:
        warnings.append(
            f"Total is above ₹{RULES.high_value_above}, so the user must confirm twice."
        )
    return CartOut(
        restaurant_id=r and r.id,
        restaurant_name=r and r.name,
        items=[
            CartLine(
                dish_id=i.dish_id, name=i.dish.name, price=i.dish.price, quantity=i.quantity,
                line_total=i.dish.price * i.quantity, spice_level=i.dish.spice_level,
                veg_type=i.dish.veg_type, allergens=i.dish.allergens,
            )
            for i in cart.items
        ],
        subtotal=subtotal, delivery_fee=fee, total=total, eta_minutes=eta,
        avoid_allergens=cart.avoid_allergens, veg_only=cart.veg_only, warnings=warnings,
    )  # fmt: skip


def check_restaurant(user: User, r: Restaurant) -> None:
    if not r.is_open:
        raise TwiggyError(
            "RESTAURANT_CLOSED", f"{r.name} is closed and cannot take orders. Try another one."
        )
    if r.city != user.city:
        raise TwiggyError(
            "OUT_OF_AREA",
            f"{r.name} is in {r.city} and does not deliver to {user.city}. "
            "Use search_restaurants to find dishes in the user's city.",
        )


def check_quantity(quantity: int, minimum: int) -> None:
    if not minimum <= quantity <= RULES.max_quantity:
        raise TwiggyError(
            "INVALID_QUANTITY", f"quantity must be from {minimum} to {RULES.max_quantity}."
        )


def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    avoid_allergens: list[str] | None = None,
    veg_only: bool = False,
) -> CartOut:
    check_quantity(quantity, 1)
    dish = db.get(Dish, dish_id.strip().upper())
    if not dish:
        raise TwiggyError(
            "DISH_NOT_FOUND",
            f"No dish has id '{dish_id[:20]}'. Use a dish_id from search_restaurants or get_menu.",
            404,
        )
    cart = load_cart(db, user)
    # Limits stated in chat are merged in, never removed here.
    cart.avoid_allergens = sorted({*cart.avoid_allergens, *normalize_allergens(avoid_allergens)})
    cart.veg_only = cart.veg_only or veg_only

    check_restaurant(user, dish.restaurant)
    check_dish(user, cart, dish)
    current = cart_restaurant(cart)
    if current and current.id != dish.restaurant_id:
        raise TwiggyError(
            "CART_RESTAURANT_CONFLICT",
            f"The cart already has dishes from {current.name}. One order is one restaurant: ask "
            "the user, then set the current items to quantity 0 with update_cart_item first.",
        )
    line = next((i for i in cart.items if i.dish_id == dish.id), None)
    if line:
        check_quantity(line.quantity + quantity, 1)
        line.quantity += quantity
    else:
        cart.items.append(CartItem(dish_id=dish.id, dish=dish, quantity=quantity))
    db.flush()
    return cart_out(user, cart)


def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> CartOut:
    check_quantity(quantity, 0)
    cart = load_cart(db, user)
    line = next((i for i in cart.items if i.dish_id == dish_id.strip().upper()), None)
    if not line:
        raise TwiggyError(
            "NOT_IN_CART", "That dish is not in the cart. Use view_cart to see what is.", 404
        )
    if quantity == 0:
        cart.items.remove(line)
    else:
        check_dish(user, cart, line.dish)
        line.quantity = quantity
    db.flush()
    return cart_out(user, cart)


def clear_cart(db: Session, user: User) -> CartOut:
    """Used by the web app's Clear button; also resets limits stated in chat."""
    cart = load_cart(db, user)
    cart.items.clear()
    cart.avoid_allergens, cart.veg_only = [], False
    db.flush()
    return cart_out(user, cart)


# ---------- preview and place ----------


def fingerprint(user: User, cart: CartOut) -> str:
    """Hash of everything the user agrees to. Any change makes an old confirmation useless."""
    agreed = {
        "items": [[i.dish_id, i.quantity, i.price] for i in cart.items],
        "total": cart.total,
        "address": [user.address, user.lat, user.lng],
        "diet": user.diet,
        "allergens": sorted({*user.allergens, *cart.avoid_allergens}),
    }
    return hashlib.sha256(json.dumps(agreed, sort_keys=True).encode()).hexdigest()


def check_cart(user: User, cart: Cart) -> None:
    if not cart.items:
        raise TwiggyError("CART_EMPTY", "The cart is empty. Add a dish first.")
    check_restaurant(user, cart_restaurant(cart))
    for item in cart.items:
        check_dish(user, cart, item.dish)


def new_confirmation(db: Session, user: User, cart: CartOut, step: str) -> tuple[str, datetime]:
    """Only the newest confirmation of a user is ever valid."""
    db.execute(
        delete(Confirmation).where(Confirmation.user_id == user.id, Confirmation.used_at.is_(None))
    )
    plain = f"conf_{secrets.token_urlsafe(18)}"
    expires = now() + timedelta(minutes=RULES.confirmation_minutes)
    db.add(Confirmation(
        id_hash=sha256(plain), user_id=user.id, fingerprint=fingerprint(user, cart),
        total=cart.total, step=step, expires_at=expires,
    ))  # fmt: skip
    db.flush()
    return plain, expires


def preview_order(db: Session, user: User) -> Preview:
    cart = load_cart(db, user)
    check_cart(user, cart)
    out = cart_out(user, cart)
    confirmation_id, expires = new_confirmation(db, user, out, "first")
    high = out.total > RULES.high_value_above
    return Preview(
        cart=out, address=user.address, confirmation_id=confirmation_id,
        expires_at=expires.isoformat(), needs_second_confirmation=high,
        next_step="Show the user the items, total, address and warnings. Call place_order only "
        "after they reply yes."
        + (" This total needs a second yes after that." if high else ""),
    )  # fmt: skip


def place_order(db: Session, user: User, confirmation_id: str) -> OrderOut | TwiggyError:
    """Place the previewed order.

    The high-value case returns its error instead of raising it, because the second
    confirmation created here has to be committed.
    """
    cart = load_cart(db, user)  # takes the per-user lock before anything is checked
    row = db.get(Confirmation, sha256(confirmation_id.strip()))
    if not row or row.user_id != user.id:
        raise TwiggyError(
            "CONFIRMATION_INVALID",
            "That confirmation id is not valid. Call preview_order, show it, and wait for a yes.",
        )
    if row.order_id:  # a retry, perhaps because the first reply was lost
        raise TwiggyError(
            "CONFIRMATION_USED",
            f"That confirmation id already placed order {row.order_id}. Nothing was ordered again. "
            "Use track_order to see it.",
            409,
            order_id=row.order_id,
        )
    if row.used_at:
        raise TwiggyError("CONFIRMATION_USED", "That confirmation id was already used.", 409)
    if row.expires_at <= now():
        raise TwiggyError(
            "CONFIRMATION_EXPIRED", "That confirmation id has expired. Call preview_order again."
        )
    check_cart(user, cart)
    out = cart_out(user, cart)
    if row.fingerprint != fingerprint(user, out):
        raise TwiggyError(
            "CART_CHANGED", "The cart or profile changed after the preview. Call preview_order."
        )
    # Single use, even if two requests race: only one UPDATE can match used_at IS NULL.
    claimed = db.execute(
        update(Confirmation)
        .where(Confirmation.id_hash == row.id_hash, Confirmation.used_at.is_(None))
        .values(used_at=now())
    )
    if claimed.rowcount != 1:
        raise TwiggyError("CONFIRMATION_USED", "That confirmation id was already used.", 409)

    if out.total > RULES.high_value_above and row.step == "first":
        second, expires = new_confirmation(db, user, out, "high_value")
        return TwiggyError(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"Not ordered yet. ₹{out.total} is above ₹{RULES.high_value_above}: ask the user to "
            "confirm this amount again, and only after a new yes call place_order with the new "
            "confirmation_id.",
            confirmation_id=second, expires_at=expires.isoformat(), total=out.total,
        )  # fmt: skip

    order = Order(
        id=f"TWG-{secrets.token_hex(4).upper()}", user_id=user.id,
        restaurant_id=out.restaurant_id, restaurant_name=out.restaurant_name,
        address=user.address, subtotal=out.subtotal, delivery_fee=out.delivery_fee,
        total=out.total, eta_minutes=out.eta_minutes, placed_at=now(),
        items=[
            OrderItem(dish_id=i.dish_id, name=i.name, price=i.price, quantity=i.quantity)
            for i in out.items
        ],
    )  # fmt: skip
    db.add(order)
    row.order_id = order.id
    clear_cart(db, user)
    db.flush()
    return order_out(order)


# ---------- orders ----------


def order_status(order: Order, at: datetime | None = None) -> str:
    """The simulator: status is a function of time since placing, so nothing runs in between."""
    if order.cancelled_at:
        return "CANCELLED"
    elapsed = ((at or now()) - order.placed_at).total_seconds()
    return [status for status, start in ORDER_TIMELINE if elapsed >= start or start == 0][-1]


def order_out(order: Order) -> OrderOut:
    status = order_status(order)
    elapsed = (now() - order.placed_at).total_seconds()
    total_seconds = ORDER_TIMELINE[-1][1]
    left = max(0.0, 1 - elapsed / total_seconds) * order.eta_minutes
    done = status in ("DELIVERED", "CANCELLED")
    timeline = [
        TimelineStep(
            status=s, at=(order.placed_at + timedelta(seconds=start)).isoformat(),
            reached=elapsed >= start,
        )
        for s, start in ORDER_TIMELINE
    ]  # fmt: skip
    if order.cancelled_at:
        timeline = [t for t in timeline if t.at <= order.cancelled_at.isoformat()]
        timeline.append(
            TimelineStep(status="CANCELLED", at=order.cancelled_at.isoformat(), reached=True)
        )
    return OrderOut(
        order_id=order.id, status=status, restaurant_name=order.restaurant_name,
        items=[
            OrderLine(dish_id=i.dish_id, name=i.name, price=i.price, quantity=i.quantity)
            for i in order.items
        ],
        subtotal=order.subtotal, delivery_fee=order.delivery_fee, total=order.total,
        address=order.address, placed_at=order.placed_at.isoformat(),
        minutes_left=0 if done else max(1, math.ceil(left)),
        can_cancel=status in ("PLACED", "ACCEPTED", "PREPARING"), timeline=timeline,
    )  # fmt: skip


def find_order(db: Session, user: User, order_id: str | None = None) -> Order:
    query = select(Order).where(Order.user_id == user.id).options(selectinload(Order.items))
    if order_id:
        query = query.where(Order.id == order_id.strip().upper())
    order = db.scalar(query.order_by(Order.placed_at.desc()).limit(1).with_for_update())
    if not order:
        raise TwiggyError("ORDER_NOT_FOUND", "No such order for this user.", 404)
    return order


def track_order(db: Session, user: User, order_id: str | None = None) -> OrderOut:
    return order_out(find_order(db, user, order_id))


def cancel_order(db: Session, user: User, order_id: str) -> OrderOut:
    order = find_order(db, user, order_id)
    status = order_status(order)
    if status not in ("PLACED", "ACCEPTED", "PREPARING"):
        raise TwiggyError(
            "CANNOT_CANCEL", f"Order {order.id} is {status} and can no longer be cancelled."
        )
    order.cancelled_at = now()
    db.flush()
    return order_out(order)


def list_orders(db: Session, user: User, limit: int = 20) -> list[OrderOut]:
    rows = db.scalars(
        select(Order).where(Order.user_id == user.id).options(selectinload(Order.items))
        .order_by(Order.placed_at.desc()).limit(limit)
    )  # fmt: skip
    return [order_out(o) for o in rows]


def usual_dishes(db: Session, user: User, limit: int = 3) -> list[dict]:
    """Most-ordered dishes that are still safe for this user (preference memory)."""
    orders = db.scalars(
        select(Order).where(Order.user_id == user.id, Order.cancelled_at.is_(None))
        .options(selectinload(Order.items)).order_by(Order.placed_at.desc()).limit(50)
    )  # fmt: skip
    counts: dict[str, dict] = {}
    for order in orders:
        for i in order.items:
            entry = counts.setdefault(
                i.dish_id,
                {"dish_id": i.dish_id, "name": i.name, "restaurant": order.restaurant_name,
                 "times": 0},
            )  # fmt: skip
            entry["times"] += 1
    safe = []
    for entry in sorted(counts.values(), key=lambda e: -e["times"]):
        dish = db.get(Dish, entry["dish_id"])
        if dish and dish.restaurant.is_open and dish.restaurant.city == user.city:
            if not block_reason(user, dish):
                safe.append(entry)
    return safe[:limit]
