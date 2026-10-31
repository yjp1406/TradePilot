"""Idempotent startup bootstrap for containerized deploys.

Creates tables, then seeds reference data (instruments, option contracts,
demo users) ONLY when the database is empty. On every subsequent restart it
is a no-op, so a redeploy against a persistent Postgres volume never wipes
user positions, orders, trades, or baskets.

Run as: python -m app.bootstrap
"""

from .db import Base, engine, SessionLocal
from .models import User


def _is_empty() -> bool:
    db = SessionLocal()
    try:
        return db.query(User).first() is None
    finally:
        db.close()


def main() -> None:
    Base.metadata.create_all(bind=engine)

    if _is_empty():
        print("Empty database detected -- running first-time seed")
        # Importing app.seed executes the seed script as a module.
        from . import seed  # noqa: F401
        print("Bootstrap seed complete")
    else:
        print("Database already populated -- skipping seed")


if __name__ == "__main__":
    main()
