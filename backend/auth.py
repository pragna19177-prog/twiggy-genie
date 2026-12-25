"""Passwords and tokens."""
import os
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash

from db import SessionLocal  # importing db also loads .env
from models import User

SECRET = os.environ["JWT_SECRET"]  # signs tokens; keep it private
hasher = PasswordHash.recommended()  # Argon2
bearer = HTTPBearer()  # reads the "Authorization: Bearer <token>" header


def make_token(user_id: int) -> str:
    expires = datetime.now(timezone.utc) + timedelta(days=7)
    return jwt.encode({"sub": str(user_id), "exp": expires}, SECRET, algorithm="HS256")


def user_from_token(token: str) -> User | None:
    """Returns the user, or None if the token is fake or expired."""
    try:
        data = jwt.decode(token, SECRET, algorithms=["HS256"], options={"require": ["sub", "exp"]})
    except jwt.InvalidTokenError:
        return None
    with SessionLocal() as session:
        return session.get(User, int(data["sub"]))


def current_user(creds: HTTPAuthorizationCredentials = Depends(bearer)) -> User:
    user = user_from_token(creds.credentials)
    if user is None:
        raise HTTPException(401, "Invalid or expired token")
    return user
