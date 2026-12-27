"""All ordering rules. The API now, and the MCP tools next, both call these functions."""
import math
import secrets
import time
from collections import Counter

from sqlalchemy import delete, select, update

from db import SessionLocal
from models import CartItem, Dish, Order, Preview, Restaurant, User

PREVIEW_SECONDS = 300      # a confirmation id lasts 5 minutes
LARGE_ORDER = 2000         # rupees; above this we ask a second time
MINUTES_PER_KM = 3         # our simple travel-time assumption
# Simulated status, by minutes since the order was placed.
STAGES = [(8, "DELIVERED"), (5, "OUT_FOR_DELIVERY"), (2, "PREPARING"), (1, "ACCEPTED"), (0, "PLACED")]


class ShopError(Exception):
    """A rule was broken. The message is safe to show the user."""


# ---------- safety rules ----------

def unsafe_reason(user: User, dish: Dish) -> str | None:
    found = set(dish.allergens) & set(user.allergens)
    if found:
        return f"{dish.name} contains your allergen: {', '.join(sorted(found))}"
    allowed = {
        "veg": dish.veg_type == "veg",
        "jain": dish.veg_type == "veg" and dish.jain_friendly,
        "eggetarian": dish.veg_type in ("veg", "egg"),
        "nonveg": True,
    }[user.diet]
    return None if allowed else f"{dish.name} does not fit your {user.diet} diet"


def check_restaurant(user: User, restaurant: Restaurant):
    if restaurant.city != user.city:
        raise ShopError(f"{restaurant.name} does not deliver to {user.city}")
    if not restaurant.is_open:
        raise ShopError(f"{restaurant.name} is closed")


# ---------- distance and ETA ----------

def distance_km(session, restaurant: Restaurant) -> float:
    """Distance from the city centre (the average restaurant position)."""
    rows = session.execute(select(Restaurant.lat, Restaurant.lng)
                           .where(Restaurant.city == restaurant.city)).all()
    lat = sum(r.lat for r in rows) / len(rows)
    lng = sum(r.lng for r in rows) / len(rows)
    north = (restaurant.lat - lat) * 111  # about 111 km per degree
    east = (restaurant.lng - lng) * 111 * math.cos(math.radians(lat))
    return math.hypot(north, east)


def travel_minutes(session, restaurant) -> int:
    return math.ceil(distance_km(session, restaurant) * MINUTES_PER_KM)


def dish_info(dish: Dish, travel: int) -> dict:
    return {"dish_id": dish.id, "name": dish.name, "price": dish.price, "veg_type": dish.veg_type,
            "spice_level": dish.spice_level, "allergens": dish.allergens,
            "rating": dish.rating, "eta_minutes": dish.prep_minutes + travel}


# ---------- memory from past orders ----------

def favourites(user: User) -> list[dict]:
    """The user's most ordered dishes, leaving out any that are no longer safe for them."""
    with SessionLocal() as session:
        orders = session.scalars(select(Order).where(Order.user_id == user.id,
                                                     Order.cancelled.is_(False))).all()
        counts = Counter()
        for order in orders:
            for item in order.cart["items"]:
                counts[item["dish_id"]] += item["quantity"]
        result = []
        for dish_id, times in counts.most_common():
            dish = session.get(Dish, dish_id)
            restaurant = session.get(Restaurant, dish.restaurant_id)
            if (unsafe_reason(user, dish) is None and restaurant.is_open
                    and restaurant.city == user.city):
                result.append({"dish_id": dish_id, "name": dish.name,
                               "restaurant": restaurant.name, "times": times})
        return result[:3]


# ---------- search and menu ----------

def search_restaurants(user: User, cuisine: str = "", query: str = "", veg_only: bool = False,
                       max_price: int | None = None, min_rating: float = 0,
                       max_eta: int | None = None, min_spice: int = 0,
                       max_spice: int = 5, limit: int = 8) -> list[dict]:
    """Open restaurants in the user's city that have dishes this user can safely eat."""
    results = []
    with SessionLocal() as session:
        stmt = select(Restaurant).where(Restaurant.city == user.city, Restaurant.is_open,
                                        Restaurant.rating >= min_rating)
        if cuisine:
            stmt = stmt.where(Restaurant.cuisine.ilike(cuisine))
        for restaurant in session.scalars(stmt.order_by(Restaurant.rating.desc())).all():
            travel = travel_minutes(session, restaurant)
            dishes = session.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id)
                                     .order_by(Dish.rating.desc())).all()
            matches = [
                dish_info(d, travel) for d in dishes
                if unsafe_reason(user, d) is None
                and query.lower() in f"{d.name} {restaurant.name}".lower()
                and (not veg_only or d.veg_type == "veg")
                and (max_price is None or d.price <= max_price)
                and min_spice <= d.spice_level <= max_spice
                and (max_eta is None or d.prep_minutes + travel <= max_eta)
            ]
            if matches:
                results.append({"restaurant_id": restaurant.id, "name": restaurant.name,
                                "cuisine": restaurant.cuisine, "rating": restaurant.rating,
                                "matching_dishes": matches[:3]})
            if len(results) >= limit:
                break
    return results


def get_menu(user: User, restaurant_id: str) -> dict:
    with SessionLocal() as session:
        restaurant = session.get(Restaurant, restaurant_id)
        if restaurant is None:
            raise ShopError("Restaurant not found")
        travel = travel_minutes(session, restaurant)
        dishes = session.scalars(select(Dish).where(Dish.restaurant_id == restaurant_id)
                                 .order_by(Dish.id)).all()
        return {"restaurant_id": restaurant.id, "name": restaurant.name,
                "city": restaurant.city, "is_open": restaurant.is_open,
                # The stored description is untrusted and can hide instructions, so it is
                # never sent to any AI. We write our own safe sentence instead.
                "description": f"{restaurant.cuisine} restaurant in {restaurant.city}",
                "dishes": [{**dish_info(d, travel), "blocked_reason": unsafe_reason(user, d)}
                           for d in dishes]}


# ---------- cart ----------

def build_cart(session, user: User) -> dict:
    """Prices always come from the database, never from the AI or the browser."""
    rows = session.execute(select(CartItem, Dish).join(Dish, CartItem.dish_id == Dish.id)
                           .where(CartItem.user_id == user.id).order_by(Dish.id)).all()
    if not rows:
        return {"restaurant_id": None, "items": [], "total": 0}
    restaurant = session.get(Restaurant, rows[0].Dish.restaurant_id)
    items = [{"dish_id": d.id, "name": d.name, "price": d.price, "quantity": c.quantity}
             for c, d in rows]
    total = sum(i["price"] * i["quantity"] for i in items)
    eta = max(d.prep_minutes for _, d in rows) + travel_minutes(session, restaurant)
    return {"restaurant_id": restaurant.id, "restaurant_name": restaurant.name,
            "items": items, "total": total, "eta_minutes": eta,
            "over_default_budget": total > user.budget}


def view_cart(user: User) -> dict:
    with SessionLocal() as session:
        return build_cart(session, user)


def add_to_cart(user: User, dish_id: str, quantity: int = 1) -> dict:
    """Sets the quantity of a dish. Quantity 0 removes it."""
    if not 0 <= quantity <= 20:
        raise ShopError("Quantity must be between 0 and 20")
    with SessionLocal() as session:
        item = session.get(CartItem, (user.id, dish_id))
        if quantity == 0:
            if item:
                session.delete(item)
        else:
            dish = session.get(Dish, dish_id)
            if dish is None:
                raise ShopError("Dish not found")
            check_restaurant(user, session.get(Restaurant, dish.restaurant_id))
            reason = unsafe_reason(user, dish)
            if reason:
                raise ShopError(reason)
            cart = build_cart(session, user)
            if cart["restaurant_id"] not in (None, dish.restaurant_id):
                raise ShopError("Your cart has another restaurant's dishes. Remove them first.")
            if item:
                item.quantity = quantity
            else:
                session.add(CartItem(user_id=user.id, dish_id=dish_id, quantity=quantity))
        session.commit()
        return build_cart(session, user)


def check_cart(session, user: User) -> dict:
    """Re-check everything: the menu or the user's profile may have changed."""
    cart = build_cart(session, user)
    if not cart["items"]:
        raise ShopError("Your cart is empty")
    check_restaurant(user, session.get(Restaurant, cart["restaurant_id"]))
    for item in cart["items"]:
        reason = unsafe_reason(user, session.get(Dish, item["dish_id"]))
        if reason:
            raise ShopError(reason)
    return cart


# ---------- preview, place, track, cancel ----------

def preview_order(user: User) -> dict:
    with SessionLocal() as session:
        cart = check_cart(session, user)
        preview = Preview(id=secrets.token_urlsafe(12), user_id=user.id, cart=cart,
                          expires_at=time.time() + PREVIEW_SECONDS)
        session.add(preview)
        session.commit()
        return {"confirmation_id": preview.id, "expires_in_seconds": PREVIEW_SECONDS,
                "needs_extra_confirmation": cart["total"] > LARGE_ORDER, **cart}


def place_order(user: User, confirmation_id: str, confirm_large_order: bool = False) -> dict:
    with SessionLocal() as session:
        # Lock this user's row so two orders cannot be placed at the same moment.
        session.get(User, user.id, with_for_update=True)
        preview = session.get(Preview, confirmation_id)
        if preview is None or preview.user_id != user.id:
            raise ShopError("Invalid confirmation id. Call preview_order first.")
        if preview.used or time.time() > preview.expires_at:
            raise ShopError("Confirmation id was already used or has expired")
        cart = check_cart(session, user)
        if cart != preview.cart:
            raise ShopError("The cart changed after the preview. Preview again.")
        if cart["total"] > LARGE_ORDER and not confirm_large_order:
            raise ShopError(f"Order is above Rs {LARGE_ORDER}. Ask the user to confirm again.")
        # Marks the id as used in one step, so two requests cannot both place it.
        claimed = session.execute(update(Preview)
                                  .where(Preview.id == preview.id, Preview.used.is_(False))
                                  .values(used=True))
        if claimed.rowcount != 1:
            raise ShopError("Confirmation id was already used")
        order = Order(id="O-" + secrets.token_hex(5), user_id=user.id, cart=cart,
                      placed_at=time.time())
        session.add(order)
        session.execute(delete(CartItem).where(CartItem.user_id == user.id))
        session.commit()
        return order_info(order)


def order_info(order: Order) -> dict:
    """Status is worked out from the clock, so no background program is needed."""
    minutes = (time.time() - order.placed_at) / 60
    status = "CANCELLED" if order.cancelled else next(s for m, s in STAGES if minutes >= m)
    return {"order_id": order.id, "status": status, **order.cart}


def own_order(session, user: User, order_id: str) -> Order:
    order = session.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise ShopError("Order not found")  # same message, so others' ids stay hidden
    return order


def track_order(user: User, order_id: str) -> dict:
    with SessionLocal() as session:
        return order_info(own_order(session, user, order_id))


def cancel_order(user: User, order_id: str) -> dict:
    with SessionLocal() as session:
        order = own_order(session, user, order_id)
        status = order_info(order)["status"]
        if status not in ("PLACED", "ACCEPTED"):
            raise ShopError(f"Cannot cancel: the order is {status}")
        order.cancelled = True
        session.commit()
        return order_info(order)
