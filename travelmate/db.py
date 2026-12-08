"""Database: users, their saved trips and their booking drafts.

SQLite by default (a file next to the project), or any database SQLAlchemy supports via DATABASE_URL,
for example a free hosted Postgres. Only SQLAlchemy Core is used: plain tables and simple queries."""
import json
import time

from sqlalchemy import (Column, Float, ForeignKey, Integer, MetaData, String, Table, Text, create_engine,
                        delete, insert, select, update)
from sqlalchemy.exc import IntegrityError

from travelmate import config

metadata = MetaData()

users = Table(
    "users", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("username", String(40), unique=True, nullable=False),   # stored in lower case
    Column("password_hash", String(255), nullable=False),          # never the password itself
    Column("created_at", Float, nullable=False),
)

trips = Table(
    "trips", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("title", Text, nullable=False),
    Column("payload", Text, nullable=False),        # JSON: the answer and the tool results
    Column("created_at", Float, nullable=False),
)

drafts = Table(
    "drafts", metadata,
    Column("id", String(20), primary_key=True),     # e.g. DR-1A2B3C4D
    Column("user_id", Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True),
    Column("kind", String(10), nullable=False),
    Column("offer_id", Text, nullable=False),       # provider ids can be very long (LiteAPI)
    Column("title", Text, nullable=False),
    Column("total_price", Float, nullable=False),
    Column("currency", String(10), nullable=False),
    Column("details", Text, nullable=False),        # JSON
    Column("search_params", Text, nullable=False),  # JSON
    Column("created_at", Float, nullable=False),
    Column("expires_at", Float, nullable=False),
    Column("provider", String(20), nullable=False),
    Column("provider_total", Float, nullable=False),
    Column("provider_currency", String(10), nullable=False),
    Column("status", String(20), nullable=False),
    Column("confirmation_code", Text, nullable=True),
    Column("checkout_id", Text, nullable=True),
)

_engine = None
_engine_url = None


def engine():
    """The shared engine, created on first use (and again if DATABASE_URL changes, e.g. in tests)."""
    global _engine, _engine_url
    if _engine is None or _engine_url != config.DATABASE_URL:
        url = config.DATABASE_URL
        for old in ("postgres://", "postgresql://"):   # use the psycopg 3 driver for Postgres
            if url.startswith(old):
                url = "postgresql+psycopg://" + url[len(old):]
        args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        _engine = create_engine(url, connect_args=args, pool_pre_ping=True)
        _engine_url = config.DATABASE_URL
        metadata.create_all(_engine)                 # creates missing tables, never drops data
    return _engine


class DuplicateError(Exception):
    """A unique value (such as a username) already exists."""


# ------------------------------------------------------------------ users
def add_user(username: str, password_hash: str) -> int:
    try:
        with engine().begin() as conn:
            result = conn.execute(insert(users).values(username=username, password_hash=password_hash,
                                                       created_at=time.time()))
            return int(result.inserted_primary_key[0])
    except IntegrityError:
        raise DuplicateError("That username is taken.")


def find_user(username: str) -> dict | None:
    with engine().connect() as conn:
        row = conn.execute(select(users).where(users.c.username == username)).mappings().first()
    return dict(row) if row else None


# ------------------------------------------------------------------ trips
def save_trip(user_id: int, title: str, trip: dict) -> int:
    with engine().begin() as conn:
        result = conn.execute(insert(trips).values(user_id=user_id, title=title[:200], created_at=time.time(),
                                                   payload=json.dumps(trip, ensure_ascii=False, default=str)))
        return int(result.inserted_primary_key[0])


def list_trips(user_id: int, limit: int = 20) -> list[dict]:
    with engine().connect() as conn:
        rows = conn.execute(select(trips.c.id, trips.c.title, trips.c.created_at)
                            .where(trips.c.user_id == user_id)
                            .order_by(trips.c.created_at.desc()).limit(limit)).mappings().all()
    return [dict(r) for r in rows]


def load_trip(user_id: int, trip_id: int) -> dict | None:
    """Only the owner can load a trip."""
    with engine().connect() as conn:
        row = conn.execute(select(trips.c.payload).where(trips.c.id == trip_id, trips.c.user_id == user_id)).first()
    return json.loads(row[0]) if row else None


def update_trip(user_id: int, trip_id: int, trip: dict) -> None:
    with engine().begin() as conn:
        conn.execute(update(trips).where(trips.c.id == trip_id, trips.c.user_id == user_id)
                     .values(payload=json.dumps(trip, ensure_ascii=False, default=str)))


def delete_trip(user_id: int, trip_id: int) -> None:
    with engine().begin() as conn:
        conn.execute(delete(trips).where(trips.c.id == trip_id, trips.c.user_id == user_id))


# ------------------------------------------------------------------ drafts
_JSON_FIELDS = ("details", "search_params")


def save_draft(row: dict) -> None:
    """Insert or update one draft (row = the draft's fields)."""
    values = {k: (json.dumps(v, ensure_ascii=False, default=str) if k in _JSON_FIELDS else v)
              for k, v in row.items()}
    with engine().begin() as conn:
        done = conn.execute(update(drafts).where(drafts.c.id == values["id"]).values(**values)).rowcount
        if not done:
            conn.execute(insert(drafts).values(**values))


def load_draft(draft_id: str) -> dict | None:
    with engine().connect() as conn:
        row = conn.execute(select(drafts).where(drafts.c.id == draft_id)).mappings().first()
    return _decode(row) if row else None


def list_drafts(user_id: int, limit: int = 50) -> list[dict]:
    with engine().connect() as conn:
        rows = conn.execute(select(drafts).where(drafts.c.user_id == user_id)
                            .order_by(drafts.c.created_at.desc()).limit(limit)).mappings().all()
    return [_decode(r) for r in rows]


def _decode(row) -> dict:
    out = dict(row)
    for k in _JSON_FIELDS:
        out[k] = json.loads(out[k])
    return out
