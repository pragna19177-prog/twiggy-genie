"""Connects our Python code to the database."""
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

ROOT = Path(__file__).resolve().parent.parent  # the twiggy-genie folder
load_dotenv(ROOT / ".env", encoding="utf-8-sig")  # read secrets from .env

url = os.environ["DATABASE_URL"]
# Supabase gives "postgresql://..."; this tells SQLAlchemy to use psycopg.
url = url.replace("postgresql://", "postgresql+psycopg://", 1)

engine = create_engine(url, pool_pre_ping=True)  # the connection
SessionLocal = sessionmaker(engine)              # a "conversation" with the DB


class Base(DeclarativeBase):
    """All our tables inherit from this."""
