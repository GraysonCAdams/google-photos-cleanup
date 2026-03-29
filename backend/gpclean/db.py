import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .config import settings

_SCHEMA = """
CREATE TABLE IF NOT EXISTS photos (
    media_key TEXT PRIMARY KEY,
    dedup_key TEXT UNIQUE,
    thumb_url TEXT,
    res_width INTEGER,
    res_height INTEGER,
    timestamp INTEGER,
    filename TEXT,
    is_favorite BOOLEAN DEFAULT FALSE,
    is_archived BOOLEAN DEFAULT FALSE,

    -- Analysis
    classification TEXT CHECK(classification IN ('keep','delete','maybe','duplicate')),
    tier_reached INTEGER DEFAULT 0,
    blur_score REAL,
    exposure_score REAL,
    phash TEXT,
    duplicate_group_id TEXT,
    is_best_in_group BOOLEAN DEFAULT FALSE,
    topiq_score REAL,
    nima_score REAL,
    combined_score REAL,
    vlm_reason TEXT,

    -- User override
    user_override TEXT CHECK(user_override IN ('keep','delete',NULL)),
    scanned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    deleted_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_classification ON photos(classification);
CREATE INDEX IF NOT EXISTS idx_combined_score ON photos(combined_score);
CREATE INDEX IF NOT EXISTS idx_duplicate_group ON photos(duplicate_group_id);
CREATE INDEX IF NOT EXISTS idx_phash ON photos(phash);
"""


def init_db(db_path: Path | None = None) -> None:
    path = db_path or settings.db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(path)) as conn:
        conn.executescript(_SCHEMA)
        conn.execute("PRAGMA journal_mode=WAL")


@contextmanager
def get_db(db_path: Path | None = None):
    path = db_path or settings.db_path
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert_photos(photos: list[dict[str, Any]], db_path: Path | None = None) -> int:
    """Insert or update photos. Returns count of new inserts."""
    inserted = 0
    with get_db(db_path) as conn:
        for p in photos:
            cursor = conn.execute(
                """INSERT INTO photos (media_key, dedup_key, thumb_url, res_width, res_height,
                   timestamp, filename, is_favorite, is_archived)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(media_key) DO UPDATE SET
                     thumb_url = excluded.thumb_url,
                     is_favorite = excluded.is_favorite,
                     is_archived = excluded.is_archived
                """,
                (
                    p["media_key"],
                    p.get("dedup_key"),
                    p.get("thumb_url"),
                    p.get("res_width"),
                    p.get("res_height"),
                    p.get("timestamp"),
                    p.get("filename"),
                    p.get("is_favorite", False),
                    p.get("is_archived", False),
                ),
            )
            if cursor.rowcount > 0:
                inserted += 1
    return inserted


def update_scores(media_key: str, scores: dict[str, Any], db_path: Path | None = None) -> None:
    """Update analysis scores for a photo."""
    allowed = {
        "classification", "tier_reached", "blur_score", "exposure_score",
        "phash", "duplicate_group_id", "is_best_in_group",
        "topiq_score", "nima_score", "combined_score", "vlm_reason",
    }
    updates = {k: v for k, v in scores.items() if k in allowed}
    if not updates:
        return
    set_clause = ", ".join(f"{k} = ?" for k in updates)
    values = list(updates.values()) + [media_key]
    with get_db(db_path) as conn:
        conn.execute(f"UPDATE photos SET {set_clause} WHERE media_key = ?", values)


def set_user_override(media_key: str, decision: str, db_path: Path | None = None) -> None:
    with get_db(db_path) as conn:
        conn.execute(
            "UPDATE photos SET user_override = ? WHERE media_key = ?",
            (decision, media_key),
        )


def get_stats(db_path: Path | None = None) -> dict:
    with get_db(db_path) as conn:
        total = conn.execute("SELECT COUNT(*) FROM photos").fetchone()[0]
        classified = conn.execute("SELECT COUNT(*) FROM photos WHERE classification IS NOT NULL").fetchone()[0]

        counts = {}
        for row in conn.execute(
            "SELECT classification, COUNT(*) as cnt FROM photos WHERE classification IS NOT NULL GROUP BY classification"
        ):
            counts[row["classification"]] = row["cnt"]

        return {
            "total": total,
            "classified": classified,
            "keep": counts.get("keep", 0),
            "delete": counts.get("delete", 0),
            "maybe": counts.get("maybe", 0),
            "duplicate": counts.get("duplicate", 0),
        }


def get_photos(
    classification: str | None = None,
    limit: int = 50,
    offset: int = 0,
    sort_by: str = "combined_score",
    sort_dir: str = "asc",
    db_path: Path | None = None,
) -> list[dict]:
    allowed_sorts = {"combined_score", "timestamp", "blur_score", "topiq_score", "nima_score", "scanned_at"}
    if sort_by not in allowed_sorts:
        sort_by = "combined_score"
    if sort_dir not in ("asc", "desc"):
        sort_dir = "asc"

    query = "SELECT * FROM photos WHERE classification IS NOT NULL"
    params: list[Any] = []

    if classification:
        query += " AND (classification = ? OR user_override = ?)"
        params.extend([classification, classification])

    query += f" ORDER BY {sort_by} {sort_dir} NULLS LAST LIMIT ? OFFSET ?"
    params.extend([limit, offset])

    with get_db(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]


def get_photo(media_key: str, db_path: Path | None = None) -> dict | None:
    with get_db(db_path) as conn:
        row = conn.execute("SELECT * FROM photos WHERE media_key = ?", (media_key,)).fetchone()
        return dict(row) if row else None


def get_duplicate_groups(db_path: Path | None = None) -> list[dict]:
    with get_db(db_path) as conn:
        rows = conn.execute(
            """SELECT duplicate_group_id, COUNT(*) as cnt
               FROM photos WHERE duplicate_group_id IS NOT NULL
               GROUP BY duplicate_group_id HAVING cnt > 1
               ORDER BY cnt DESC"""
        ).fetchall()

        groups = []
        for row in rows:
            members = conn.execute(
                "SELECT * FROM photos WHERE duplicate_group_id = ? ORDER BY is_best_in_group DESC, combined_score DESC",
                (row["duplicate_group_id"],),
            ).fetchall()
            groups.append({
                "group_id": row["duplicate_group_id"],
                "count": row["cnt"],
                "members": [dict(m) for m in members],
            })
        return groups
