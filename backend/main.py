"""The web API."""
import contextlib
import json
from pathlib import Path
import secrets
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, BeforeValidator, Field
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

import genie
import shop
from auth import bearer, current_user, hasher, make_token
from db import SessionLocal
from mcp_server import mcp, mcp_app
from models import User

@contextlib.asynccontextmanager
async def lifespan(app):
    async with mcp.session_manager.run():  # MCP needs this running
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)

# Different spellings must mean the same thing, or a safety check could miss one.
ALIASES = {"peanuts": "peanut", "tree nuts": "tree_nut", "tree_nuts": "tree_nut",
           "eggs": "egg", "milk": "dairy", "soya": "soy",
           "non-veg": "nonveg", "bangalore": "bengaluru"}


def clean(value):
    if isinstance(value, str):
        value = value.strip().lower()
        return ALIASES.get(value, value)
    return value


Diet = Annotated[Literal["veg", "jain", "eggetarian", "nonveg"], BeforeValidator(clean)]
# An unknown allergen is rejected, not silently ignored.
Allergen = Annotated[Literal["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"],
                     BeforeValidator(clean)]
City = Annotated[Literal["bengaluru", "chennai", "delhi", "hyderabad", "mumbai", "pune"],
                 BeforeValidator(clean)]
Email = Annotated[str, BeforeValidator(clean), Field(pattern=r"^\S+@\S+\.\S+$")]


class Profile(BaseModel):
    diet: Diet
    allergens: list[Allergen] = []
    city: City
    budget: int = Field(500, gt=0)
    address: str = ""


class Signup(Profile):
    email: Email
    password: str = Field(min_length=8)


class Login(BaseModel):
    email: Email
    password: str


def create_user(email: str, password: str, profile: Profile) -> User:
    data = profile.model_dump(include=set(Profile.model_fields))
    data["city"] = data["city"].title()  # match the dataset: "Bengaluru"
    user = User(email=email, password_hash=hasher.hash(password), **data)
    with SessionLocal(expire_on_commit=False) as session:
        session.add(user)
        try:
            session.commit()
        except IntegrityError:
            raise HTTPException(409, "Email already registered")
    return user


def public(user: User) -> dict:
    """What we send back. Never include the password hash."""
    return {key: getattr(user, key) for key in ["email", *Profile.model_fields]}


@app.get("/health")
def health():
    with SessionLocal() as session:
        session.execute(text("SELECT 1"))  # also checks (and uses) the database
    return {"status": "ok"}


@app.post("/api/signup")
def signup(body: Signup):
    user = create_user(body.email, body.password, body)
    return {"token": make_token(user.id)}


@app.post("/api/login")
def login(body: Login):
    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.email == body.email))
    if user is None or not hasher.verify(body.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return {"token": make_token(user.id)}


@app.post("/api/eval/token")
def eval_token(profile: Profile):
    """For the competition's tests: a fresh user every time, no login needed."""
    email = f"eval-{secrets.token_hex(8)}@test.local"
    user = create_user(email, secrets.token_urlsafe(16), profile)
    return {"token": make_token(user.id)}


@app.get("/api/me")
def read_profile(user: User = Depends(current_user)):
    return public(user)


@app.put("/api/me")
def update_profile(body: Profile, user: User = Depends(current_user)):
    data = body.model_dump()
    data["city"] = data["city"].title()
    with SessionLocal() as session:
        row = session.get(User, user.id)  # only ever the logged-in user
        for key, value in data.items():
            setattr(row, key, value)
        session.commit()
        return public(row)


# ---------- shop routes: each one just calls a function in shop.py ----------

@app.exception_handler(shop.ShopError)
def shop_error(request: Request, error: shop.ShopError):
    return JSONResponse(status_code=400, content={"detail": str(error)})


@app.get("/api/restaurants")
def restaurants(cuisine: str = "", query: str = "", veg_only: bool = False,
                max_price: int | None = None, min_rating: float = 0, max_eta: int | None = None,
                min_spice: int = 0, max_spice: int = 5, user: User = Depends(current_user)):
    return shop.search_restaurants(user, cuisine, query, veg_only, max_price, min_rating,
                                   max_eta, min_spice, max_spice)


@app.get("/api/restaurants/{restaurant_id}")
def menu(restaurant_id: str, user: User = Depends(current_user)):
    return shop.get_menu(user, restaurant_id)


class CartChange(BaseModel):
    dish_id: str
    quantity: int = 1


@app.get("/api/cart")
def cart(user: User = Depends(current_user)):
    return shop.view_cart(user)


@app.post("/api/cart")
def change_cart(body: CartChange, user: User = Depends(current_user)):
    return shop.add_to_cart(user, body.dish_id, body.quantity)


@app.post("/api/orders/preview")
def preview(user: User = Depends(current_user)):
    return shop.preview_order(user)


class PlaceOrder(BaseModel):
    confirmation_id: str
    confirm_large_order: bool = False


@app.post("/api/orders")
def place(body: PlaceOrder, user: User = Depends(current_user)):
    return shop.place_order(user, body.confirmation_id, body.confirm_large_order)


@app.get("/api/orders/{order_id}")
def track(order_id: str, user: User = Depends(current_user)):
    return shop.track_order(user, order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: str, user: User = Depends(current_user)):
    return shop.cancel_order(user, order_id)


@app.get("/api/usual")
def usual(user: User = Depends(current_user)):
    return shop.favourites(user)


# ---------- Genie chat and web page ----------

class Message(BaseModel):
    message: str = Field(min_length=1, max_length=500)


@app.post("/api/chat")
def chat(body: Message, user: User = Depends(current_user),
         creds: HTTPAuthorizationCredentials = Depends(bearer)):
    async def lines():  # one JSON event per line, sent as soon as it happens
        async for event in genie.chat(user, creds.credentials, body.message):
            yield json.dumps(event) + "\n"
    return StreamingResponse(lines(), media_type="application/x-ndjson")


@app.get("/")
def page():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


app.mount("/img", StaticFiles(directory=Path(__file__).parent / "static" / "img"), name="img")


# Keep this last: it serves /mcp, and the routes above are checked first.
app.mount("/", mcp_app)