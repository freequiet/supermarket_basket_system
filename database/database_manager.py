"""SQLite database connection, schema initialization, and transaction management."""

from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator


class DatabaseManager:
    """Manages SQLite connections, foreign keys, schema creation, and indexing."""

    SCHEMA_SQL = """
    PRAGMA foreign_keys = ON;

    CREATE TABLE IF NOT EXISTS import_history (
        import_id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_name TEXT NOT NULL,
        file_hash TEXT NOT NULL UNIQUE,
        import_date TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS baskets (
        basket_id INTEGER PRIMARY KEY AUTOINCREMENT,
        member_id INTEGER NOT NULL,
        purchase_date TEXT NOT NULL,
        UNIQUE (member_id, purchase_date)
    );

    CREATE TABLE IF NOT EXISTS purchase_records (
        record_id INTEGER PRIMARY KEY AUTOINCREMENT,
        basket_id INTEGER NOT NULL,
        item_description TEXT NOT NULL,
        import_id INTEGER,
        FOREIGN KEY (basket_id) REFERENCES baskets(basket_id),
        FOREIGN KEY (import_id) REFERENCES import_history(import_id)
    );

    CREATE INDEX IF NOT EXISTS idx_purchase_records_basket
    ON purchase_records(basket_id);

    CREATE INDEX IF NOT EXISTS idx_baskets_date
    ON baskets(purchase_date);
    """

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)

    def connect(self) -> sqlite3.Connection:
        """Open a SQLite connection with foreign keys enabled and row factory set."""
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def create_tables(self) -> None:
        """Initialize tables and indexes if they do not already exist."""
        with self.connect() as conn:
            conn.executescript(self.SCHEMA_SQL)
            conn.commit()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Provide a transactional SQLite connection that commits or rolls back."""
        self.create_tables()
        conn = self.connect()
        try:
            conn.execute("BEGIN;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()