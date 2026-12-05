"""Apply db/migrations/*.sql to Postgres in order, once each.

Run: python -m app.migrate
The same files run in docker compose (initdb) and can be pasted into the Supabase SQL editor;
every statement uses IF NOT EXISTS, so running a file twice is harmless.
"""
import logging
from pathlib import Path

from sqlalchemy import text

from app.db import engine

MIGRATIONS = Path(__file__).resolve().parents[1] / "db" / "migrations"
log = logging.getLogger("migrate")


def migrate() -> list[str]:
    applied_now = []
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            " name VARCHAR(200) PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        ))
        done = {r[0] for r in conn.execute(text("SELECT name FROM schema_migrations"))}
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.name in done:
                continue
            log.info("applying %s", path.name)
            conn.exec_driver_sql(path.read_text())
            conn.execute(text("INSERT INTO schema_migrations (name) VALUES (:n)"), {"n": path.name})
            applied_now.append(path.name)
    return applied_now


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    names = migrate()
    print("applied:", ", ".join(names) if names else "nothing new")
