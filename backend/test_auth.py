"""Run with: python -m pytest backend. Uses a temporary database, not Supabase."""
import os
import tempfile

os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["JWT_SECRET"] = "test-secret-that-is-at-least-32-characters"

from fastapi.testclient import TestClient

from db import Base, engine
from main import app

Base.metadata.create_all(engine)
client = TestClient(app)
PROFILE = {"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500}


def get(token):
    return client.get("/api/me", headers={"Authorization": f"Bearer {token}"})


def test_eval_token_makes_fresh_users():
    first = client.post("/api/eval/token", json=PROFILE).json()["token"]
    second = client.post("/api/eval/token", json=PROFILE).json()["token"]
    assert get(first).json()["allergens"] == ["peanut"]
    assert get(first).json()["email"] != get(second).json()["email"]


def test_signup_and_login():
    body = {**PROFILE, "email": "a@b.com", "password": "password123"}
    assert client.post("/api/signup", json=body).status_code == 200
    assert client.post("/api/signup", json=body).status_code == 409
    assert client.post("/api/login", json=body).status_code == 200
    wrong = {**body, "password": "nope"}
    assert client.post("/api/login", json=wrong).status_code == 401


def test_bad_input_is_rejected():
    assert get("fake-token").status_code == 401
    bad = {**PROFILE, "allergens": ["peanutz"]}
    assert client.post("/api/eval/token", json=bad).status_code == 422
