"""
SQLite helpers for win rate data.

DB location: backend/data/winrates.db
Schema:
    winrates(champion, role, tier, patch, winrate, games, fetched_at)
    PRIMARY KEY (champion, role, tier, patch)

Typical usage:
    import db
    db.init_db()                        # called once at app startup
    db.upsert_winrate(...)              # called by fetch_winrates.py
    wr = db.load_latest_winrates()      # called at module load in routers
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "winrates.db"


def init_db() -> None:
    """Create the winrates table and index if they don't already exist."""
    with _connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS winrates (
                champion   TEXT    NOT NULL,
                role       TEXT    NOT NULL,
                tier       TEXT    NOT NULL DEFAULT 'emerald_plus',
                patch      TEXT    NOT NULL,
                winrate    REAL    NOT NULL,
                games      INTEGER,
                fetched_at TEXT    NOT NULL DEFAULT (datetime('now')),
                PRIMARY KEY (champion, role, tier, patch)
            )
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_champ_role "
            "ON winrates(champion, role)"
        )


@contextmanager
def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert_winrate(
    champion: str,
    role:     str,
    patch:    str,
    winrate:  float,
    tier:     str       = "emerald_plus",
    games:    int | None = None,
) -> None:
    """Insert or update a win rate row."""
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO winrates (champion, role, tier, patch, winrate, games, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
            ON CONFLICT (champion, role, tier, patch) DO UPDATE SET
                winrate    = excluded.winrate,
                games      = excluded.games,
                fetched_at = excluded.fetched_at
            """,
            (champion, role, tier, patch, winrate, games),
        )


def load_latest_winrates() -> dict[str, dict[str, float]]:
    """
    Return {champion: {role: winrate}} using the most recently fetched
    entry per (champion, role) pair.  Returns {} if the DB doesn't exist yet.
    """
    if not DB_PATH.exists():
        return {}

    with _connect() as conn:
        rows = conn.execute("""
            SELECT champion, role, winrate
            FROM   winrates
            WHERE  tier = 'emerald_plus'
              AND  fetched_at = (
                       SELECT MAX(fetched_at)
                       FROM   winrates w2
                       WHERE  w2.champion = winrates.champion
                         AND  w2.role     = winrates.role
                         AND  w2.tier     = winrates.tier
                   )
        """).fetchall()

    result: dict[str, dict[str, float]] = {}
    for row in rows:
        result.setdefault(row["champion"], {})[row["role"]] = row["winrate"]
    return result


def get_patches() -> list[str]:
    """Return all distinct patches stored in the DB, newest first."""
    if not DB_PATH.exists():
        return []
    with _connect() as conn:
        rows = conn.execute(
            "SELECT DISTINCT patch FROM winrates ORDER BY fetched_at DESC"
        ).fetchall()
    return [r["patch"] for r in rows]
