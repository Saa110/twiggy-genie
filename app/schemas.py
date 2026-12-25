"""Typed outputs shared by the REST API and the MCP tools."""

from pydantic import BaseModel, Field


class ProfileOut(BaseModel):
    diet: str
    allergens: list[str]
    city: str
    address: str
    budget: int | None


class DishOut(BaseModel):
    dish_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int = Field(description="0 (none) to 5 (very hot)")
    allergens: list[str]
    price: int = Field(description="Rupees, for one")
    prep_minutes: int
    rating: float


class DishMatch(DishOut):
    eta_minutes: int
    total_for_one: int = Field(description="Price of one plus its delivery fee, in rupees")


class MenuDish(DishOut):
    allowed: bool = Field(description="False means this user must not be given the dish")
    blocked_reason: str | None = None


class RestaurantOut(BaseModel):
    restaurant_id: str
    name: str
    city: str
    cuisine: str
    summary: str
    rating: float
    price_band: int
    open_hours: str
    is_open: bool
    distance_km: float


class RestaurantMatch(RestaurantOut):
    matching_dish_count: int
    dishes: list[DishMatch] = Field(description="Best matches that are safe for this user")


class NearMiss(DishMatch):
    restaurant_id: str
    restaurant_name: str
    missed: str = Field(description="The one request limit this dish does not meet")


class SearchResult(BaseModel):
    profile: ProfileOut = Field(description="The user's limits, already applied to the results")
    restaurants: list[RestaurantMatch]
    total_restaurants: int
    notes: list[str] = Field(description="Why results are few or empty")
    near_misses: list[NearMiss] = Field(
        description="Safe dishes that miss exactly one limit. Offer them; never add them silently"
    )


class Menu(BaseModel):
    restaurant: RestaurantOut
    dishes: list[MenuDish]
    notes: list[str]


class CartLine(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int
    line_total: int
    spice_level: int
    veg_type: str
    allergens: list[str]


class CartOut(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[CartLine]
    subtotal: int
    delivery_fee: int
    total: int = Field(description="Subtotal plus delivery fee, in rupees")
    eta_minutes: int | None
    avoid_allergens: list[str] = Field(description="Extra allergens to avoid, stated in chat")
    veg_only: bool
    warnings: list[str] = Field(description="Tell the user about each of these")


class Preview(BaseModel):
    cart: CartOut
    address: str
    confirmation_id: str = Field(description="Pass to place_order after the user says yes")
    expires_at: str
    needs_second_confirmation: bool
    next_step: str


class TimelineStep(BaseModel):
    status: str
    at: str
    reached: bool


class OrderLine(BaseModel):
    dish_id: str
    name: str
    price: int
    quantity: int


class OrderOut(BaseModel):
    order_id: str
    status: str
    restaurant_name: str
    items: list[OrderLine]
    subtotal: int
    delivery_fee: int
    total: int
    address: str
    placed_at: str
    minutes_left: int
    can_cancel: bool
    timeline: list[TimelineStep]
