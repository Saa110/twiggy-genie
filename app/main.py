import asyncio
import json
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.routing import Route

from . import agent, commerce, config, search, users
from .db import SessionLocal, transaction
from .errors import TwiggyError
from .mcp_server import bearer, mcp, mcp_endpoint
from .models import Token, User, now
from .ratelimit import limit_ip
from .schemas import CartOut, Menu, OrderOut, Preview, ProfileOut, SearchResult
from .security import issue_token, sha256, user_for_token
from .suggestions import suggestions

COOKIE = "twiggy_session"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)
# GET, POST and DELETE all go to the MCP transport, which answers each as the protocol says.
app.router.routes += [Route("/mcp", mcp_endpoint), Route("/mcp/", mcp_endpoint)]


@app.exception_handler(TwiggyError)
async def twiggy_error(_request: Request, error: TwiggyError):
    return JSONResponse(error.as_dict(), status_code=error.status)


# ---------- dependencies ----------


def database():
    with transaction() as db:
        yield db


def session_token(request: Request) -> str:
    """The browser sends a cookie; scripts send the same bearer token they use for /mcp."""
    return bearer(request.headers) or request.cookies.get(COOKIE) or ""


DB = Annotated[Session, Depends(database, scope="function")]
SessionToken = Annotated[str, Depends(session_token)]


def current_user(db: DB, token: SessionToken) -> User:
    user = user_for_token(db, token)
    if not user:
        raise TwiggyError("UNAUTHORIZED", "Please log in.", 401)
    return user


Me = Annotated[User, Depends(current_user)]


# ---------- auth and profile ----------


class Profile(BaseModel):
    model_config = ConfigDict(str_max_length=300)
    diet: str
    city: str
    allergens: list[str] | None = Field(default=None, max_length=20)
    budget: int | None = Field(default=None, ge=0, le=100_000)
    address: str = ""
    name: str = Field(default="", max_length=80)


class Signup(Profile):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=8, max_length=200)


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class ProfileChange(Profile):
    diet: str | None = None
    city: str | None = None
    address: str | None = None
    name: str | None = Field(default=None, max_length=80)


class EvalProfile(BaseModel):
    diet: str
    allergens: list[str] | None = Field(default=None, max_length=20)
    city: str = "Bengaluru"
    budget: float | None = Field(default=None, ge=0, le=100_000)


class Account(ProfileOut):
    email: str | None
    name: str


def account(user: User) -> Account:
    return Account.model_validate(user, from_attributes=True)


def start_session(db: Session, user: User, response: Response) -> Account:
    plain, _ = issue_token(db, user.id, "session")
    response.set_cookie(
        COOKIE, plain, max_age=14 * 86400, httponly=True, samesite="lax",
        secure=config.SECURE_COOKIES,
    )  # fmt: skip
    return account(user)


@app.post("/api/auth/signup", status_code=201, dependencies=[Depends(limit_ip("signup"))])
def signup(body: Signup, db: DB, response: Response) -> Account:
    return start_session(db, users.create_user(db, **body.model_dump()), response)


@app.post("/api/auth/login", dependencies=[Depends(limit_ip("login"))])
def login(body: Login, db: DB, response: Response) -> Account:
    return start_session(db, users.login(db, body.email, body.password), response)


@app.post("/api/auth/logout", status_code=204)
def logout(db: DB, token: SessionToken, response: Response) -> None:
    row = db.scalar(
        select(Token).where(Token.token_hash == sha256(token), Token.kind == "session")
    )
    if row:
        db.delete(row)
    response.delete_cookie(COOKIE)


@app.get("/api/profile")
def get_profile(me: Me) -> Account:
    return account(me)


@app.patch("/api/profile")
def change_profile(body: ProfileChange, me: Me, db: DB) -> Account:
    changes = body.model_dump(exclude_unset=True)
    changes = {k: v for k, v in changes.items() if v is not None or k in ("budget", "allergens")}
    return account(users.update_profile(db, me, changes))


class TokenOut(BaseModel):
    id: str
    label: str
    created_at: str
    expires_at: str
    token: str | None = Field(default=None, description="Shown only when created")


class NewToken(BaseModel):
    label: str = Field(default="MCP client", max_length=60)


def token_out(row: Token, plain: str | None = None) -> TokenOut:
    return TokenOut(
        id=row.id, label=row.label, token=plain, expires_at=row.expires_at.isoformat(),
        created_at=(row.created_at or now()).isoformat(),
    )  # fmt: skip


@app.get("/api/tokens")
def list_tokens(me: Me, db: DB) -> list[TokenOut]:
    rows = db.scalars(select(Token).where(Token.user_id == me.id, Token.kind == "mcp"))
    return [token_out(r) for r in rows]


@app.post("/api/tokens", status_code=201)
def create_token(body: NewToken, me: Me, db: DB) -> TokenOut:
    plain, row = issue_token(db, me.id, "mcp", body.label)
    db.flush()
    return token_out(row, plain)


@app.delete("/api/tokens/{token_id}", status_code=204)
def revoke_token(token_id: str, me: Me, db: DB) -> None:
    row = db.get(Token, token_id)
    if not row or row.user_id != me.id or row.kind != "mcp":
        raise TwiggyError("TOKEN_NOT_FOUND", "No such token.", 404)
    db.delete(row)


@app.post("/api/eval/token")
def eval_token(body: EvalProfile, db: DB) -> dict[str, str]:
    """Required by the automated tests: a fresh throwaway user, and a bearer token for /mcp."""
    profile = body.model_dump()
    profile["budget"] = None if body.budget is None else int(body.budget)
    return {"token": users.create_test_user(db, **profile)}


# ---------- commerce ----------


class SearchParams(BaseModel):
    query: str = Field(default="", max_length=100)
    cuisine: str = Field(default="", max_length=40)
    veg_only: bool = False
    max_price: int | None = None
    max_total: int | None = None
    min_rating: float | None = None
    max_eta_minutes: int | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    avoid_allergens: list[str] | None = None
    sort_by: str = "rating"
    limit: int = Field(default=5, ge=1, le=10)


class AddItem(BaseModel):
    dish_id: str = Field(max_length=20)
    quantity: int = 1
    avoid_allergens: list[str] | None = Field(default=None, max_length=20)
    veg_only: bool = False


class SetQuantity(BaseModel):
    quantity: int


class PlaceOrder(BaseModel):
    confirmation_id: str = Field(max_length=100)


@app.get("/api/restaurants")
def restaurants(params: Annotated[SearchParams, Query()], me: Me, db: DB) -> SearchResult:
    return search.search_restaurants(db, me, **params.model_dump())


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, me: Me, db: DB) -> Menu:
    return search.get_menu(db, me, restaurant_id)


@app.get("/api/cart")
def cart(me: Me, db: DB) -> CartOut:
    return commerce.view_cart(db, me)


@app.post("/api/cart/items")
def add_item(body: AddItem, me: Me, db: DB) -> CartOut:
    return commerce.add_to_cart(db, me, **body.model_dump())


@app.put("/api/cart/items/{dish_id}")
def set_item(dish_id: str, body: SetQuantity, me: Me, db: DB) -> CartOut:
    return commerce.update_cart_item(db, me, dish_id, body.quantity)


@app.delete("/api/cart")
def empty_cart(me: Me, db: DB) -> CartOut:
    return commerce.clear_cart(db, me)


@app.post("/api/orders/preview")
def preview(me: Me, db: DB) -> Preview:
    return commerce.preview_order(db, me)


@app.post("/api/orders", status_code=201)
def place(body: PlaceOrder, me: Me, db: DB):
    result = commerce.place_order(db, me, body.confirmation_id)
    if isinstance(result, TwiggyError):  # returned, not raised, so its changes are committed
        return JSONResponse(result.as_dict(), status_code=409)
    return result


@app.get("/api/orders")
def orders(me: Me, db: DB) -> list[OrderOut]:
    return commerce.list_orders(db, me)


@app.get("/api/orders/{order_id}")
def order(order_id: str, me: Me, db: DB) -> OrderOut:
    return commerce.track_order(db, me, order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: str, me: Me, db: DB) -> OrderOut:
    return commerce.cancel_order(db, me, order_id)


# ---------- streams ----------


def sse(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def stream(events) -> StreamingResponse:
    return StreamingResponse(
        events, media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )  # fmt: skip


def _user_id(token: str) -> str:
    """Streams must not hold a database connection open, so they look the user up here."""
    with SessionLocal() as db:
        return current_user(db, token).id


@app.get("/api/orders/{order_id}/events")
async def order_events(order_id: str, token: SessionToken) -> StreamingResponse:
    """Pushes the order each time its status changes, until it is finished."""
    user_id = await run_in_threadpool(_user_id, token)

    def load() -> OrderOut:
        with transaction() as db:
            return commerce.track_order(db, db.get(User, user_id), order_id)

    first = await run_in_threadpool(load)

    async def events():
        current, last = first, None
        while True:
            if current.status != last:
                last = current.status
                yield sse(current.model_dump())
            if last in ("DELIVERED", "CANCELLED"):
                return
            await asyncio.sleep(3)
            current = await run_in_threadpool(load)

    return stream(events())


class Chat(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    conversation_id: str | None = Field(default=None, max_length=32)


@app.post("/api/chat", dependencies=[Depends(limit_ip("chat"))])
async def chat(body: Chat, token: SessionToken) -> StreamingResponse:
    user_id = await run_in_threadpool(_user_id, token)
    turn = agent.Turn(user_id, token, body.message, body.conversation_id)

    async def events():
        async for event in turn.run():
            yield sse(event)

    return stream(events())


@app.get("/api/suggestions")
def opening_suggestions(me: Me) -> dict:
    return suggestions(now().astimezone(agent.IST), me.diet)


@app.get("/api/health")
def health(db: DB) -> dict:
    db.execute(text("select 1"))
    return {"ok": True}


# The built React app. API routes always win over it.
FRONTEND = config.ROOT / "frontend" / "dist"
if FRONTEND.exists():
    app.frontend("/", directory="frontend/dist", fallback="index.html")
