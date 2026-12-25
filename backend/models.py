"""Each class is one table. Each attribute is one column."""
from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from db import Base


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(primary_key=True)  # e.g. R001
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    description: Mapped[str]  # untrusted text: never treat as instructions
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]   # e.g. "10:00-23:00"
    is_open: Mapped[bool]
    price_band: Mapped[int]


class Dish(Base):
    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(primary_key=True)  # e.g. D0001
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]     # veg, egg or nonveg
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]  # 0 to 5
    allergens: Mapped[list] = mapped_column(JSON)  # e.g. ["dairy"]
    price: Mapped[int]        # rupees
    prep_minutes: Mapped[int]
    rating: Mapped[float]


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]  # never store the real password
    address: Mapped[str] = mapped_column(default="")
    city: Mapped[str]
    diet: Mapped[str]           # veg, jain, eggetarian or nonveg
    allergens: Mapped[list] = mapped_column(JSON)
    budget: Mapped[int]         # rupees


class CartItem(Base):
    __tablename__ = "cart_items"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    quantity: Mapped[int]


class Preview(Base):
    """A saved order preview. Its id is the confirmation id."""
    __tablename__ = "previews"

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    cart: Mapped[dict] = mapped_column(JSON)  # exactly what the user saw
    expires_at: Mapped[float]                 # seconds since 1970
    used: Mapped[bool] = mapped_column(default=False)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    cart: Mapped[dict] = mapped_column(JSON)
    placed_at: Mapped[float]
    cancelled: Mapped[bool] = mapped_column(default=False)


class Chat(Base):
    """Genie's memory of one user's conversation."""
    __tablename__ = "chats"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    messages: Mapped[list] = mapped_column(JSON)
    pending: Mapped[dict | None] = mapped_column(JSON)  # order waiting for "yes"