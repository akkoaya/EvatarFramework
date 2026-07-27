import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class UserProfile:
    user_id: str
    display_name: str
    preferences: dict[str, object]


class MemoryStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    preferences_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS summaries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    summary TEXT NOT NULL,
                    preferences_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                PRAGMA foreign_keys=ON;
                """
            )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def upsert_user(self, profile: UserProfile) -> None:
        with self._connect() as db:
            db.execute(
                "INSERT INTO users(user_id, display_name, preferences_json) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id) DO UPDATE SET display_name=excluded.display_name, preferences_json=excluded.preferences_json",
                (profile.user_id, profile.display_name, json.dumps(profile.preferences)),
            )

    def get_user(self, user_id: str) -> UserProfile | None:
        with self._connect() as db:
            row = db.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        if row is None:
            return None
        return UserProfile(row["user_id"], row["display_name"], json.loads(row["preferences_json"]))

    def write_summary(self, user_id: str, summary: str, preferences: dict[str, object] | None = None) -> None:
        if not summary.strip():
            raise ValueError("summary must not be empty")
        with self._connect() as db:
            db.execute(
                "INSERT INTO summaries(user_id, summary, preferences_json) VALUES (?, ?, ?)",
                (user_id, summary.strip(), json.dumps(preferences or {})),
            )

    def load_summaries(self, user_id: str, limit: int = 10) -> list[dict[str, object]]:
        with self._connect() as db:
            rows = db.execute(
                "SELECT summary, preferences_json, created_at FROM summaries WHERE user_id=? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [{"summary": r["summary"], "preferences": json.loads(r["preferences_json"]), "created_at": r["created_at"]} for r in rows]

    def delete_user(self, user_id: str) -> None:
        with self._connect() as db:
            db.execute("DELETE FROM users WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM summaries WHERE user_id=?", (user_id,))
