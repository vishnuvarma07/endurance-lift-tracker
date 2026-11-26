"""Database engine and session setup shared by the whole backend."""

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv

# Pull DATABASE_URL (and other settings) from a local .env file when present.
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

# The engine owns a pool of database connections that requests borrow and return.
engine = create_engine(DATABASE_URL)

# expire_on_commit=False keeps an object's loaded values after commit. Without
# it, every attribute is wiped on commit and the next read (for example, FastAPI
# turning the object into JSON) fires another SELECT. That's why the endpoints
# no longer call db.refresh() after each write.
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
    bind=engine
)

# Base class that every ORM model in models.py inherits from.
Base = declarative_base()
