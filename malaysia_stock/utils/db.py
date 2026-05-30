"""
Database session management and upsert helpers.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Generator, Type, TypeVar

from sqlalchemy import create_engine, inspect
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from malaysia_stock import config

# ---------------------------------------------------------------------------
# Engine & Session factory
# ---------------------------------------------------------------------------
_engine = None
_SessionFactory = None


def get_engine():
    global _engine
    if _engine is None:
        _engine = create_engine(
            config.DATABASE_URL,
            pool_size=5,
            max_overflow=10,
            pool_pre_ping=True,  # detect stale connections
            echo=False,
        )
    return _engine


def get_session_factory() -> sessionmaker:
    global _SessionFactory
    if _SessionFactory is None:
        _SessionFactory = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _SessionFactory


@contextmanager
def get_session() -> Generator[Session, None, None]:
    """Context manager yielding a database session with auto-commit/rollback."""
    factory = get_session_factory()
    session: Session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# ---------------------------------------------------------------------------
# Generic upsert helper (PostgreSQL ON CONFLICT DO UPDATE)
# ---------------------------------------------------------------------------
T = TypeVar("T")


def upsert(session: Session, model_class: Type[T], rows: list[dict]) -> int:
    """
    Perform a PostgreSQL INSERT ... ON CONFLICT DO UPDATE for a list of row dicts.

    The conflict target is assumed to be the UNIQUE constraint columns
    (ticker_id, as_of_date) for metric tables, or (symbol,) for the tickers table.

    Returns the number of rows affected.
    """
    if not rows:
        return 0

    table = model_class.__table__  # type: ignore[attr-defined]

    # Determine unique constraint columns from table inspection
    unique_cols = _get_unique_constraint_cols(table)

    stmt = pg_insert(table).values(rows)
    update_cols = {
        col.name: stmt.excluded[col.name]
        for col in table.columns
        if col.name not in unique_cols and col.name not in ("id", "created_at")
    }

    if update_cols:
        stmt = stmt.on_conflict_do_update(
            index_elements=unique_cols,
            set_=update_cols,
        )
    else:
        stmt = stmt.on_conflict_do_nothing(index_elements=unique_cols)

    result = session.execute(stmt)
    return result.rowcount


def _get_unique_constraint_cols(table) -> list[str]:
    """Extract column names from the first UNIQUE constraint on the table."""
    for constraint in table.constraints:
        from sqlalchemy import UniqueConstraint
        if isinstance(constraint, UniqueConstraint):
            return [col.name for col in constraint.columns]
    # Fallback: use primary key
    return [col.name for col in table.primary_key]


def create_all_tables() -> None:
    """Create all registered ORM tables in the database (idempotent)."""
    from malaysia_stock.models.base import Base  # avoid circular import
    Base.metadata.create_all(get_engine())
