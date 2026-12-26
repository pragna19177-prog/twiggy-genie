"""Creates the tables and loads the competition dataset into them."""
import json

from pwdlib import PasswordHash
from sqlalchemy import func, select, text

from db import ROOT, Base, SessionLocal, engine
from models import Dish, Restaurant, User


def read(filename):
    path = next((ROOT / "data").rglob(filename))  # find the file under data/
    return json.loads(path.read_text(encoding="utf-8"))


def count(session, model):
    return session.scalar(select(func.count()).select_from(model))


Base.metadata.create_all(engine)  # create tables that don't exist yet

# Supabase can expose tables on the web. This blocks that; our backend still works.
if engine.dialect.name == "postgresql":
    with engine.begin() as conn:
        for table in Base.metadata.tables:
            conn.execute(text(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY"))

with SessionLocal() as session:
    if count(session, Restaurant) == 0:  # load only once
        session.add_all(Restaurant(**row) for row in read("restaurants.json"))
        session.flush()  # restaurants must exist before their dishes
        session.add_all(Dish(**row) for row in read("dishes.json"))
        session.commit()
    # A public demo account for reviewers (listed in the README).
    demo = "demo@twiggy.test"
    if session.scalar(select(User).where(User.email == demo)) is None:
        session.add(User(email=demo, password_hash=PasswordHash.recommended().hash("TwiggyDemo123"),
                         city="Bengaluru", diet="veg", allergens=["peanut"], budget=500,
                         address="Demo address, Bengaluru"))
        session.commit()
    print("Restaurants:", count(session, Restaurant))
    print("Dishes:", count(session, Dish))
