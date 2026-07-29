from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from .contracts import Capability, ProviderInstance


class ProviderStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS provider_instances (
                    id TEXT PRIMARY KEY, capability TEXT NOT NULL, adapter_id TEXT NOT NULL,
                    display_name TEXT NOT NULL, base_url TEXT NOT NULL, model TEXT NOT NULL,
                    settings_json TEXT NOT NULL, secret_envelope TEXT, enabled INTEGER NOT NULL,
                    is_default INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS one_provider_default
                    ON provider_instances(capability) WHERE is_default = 1;
            """)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self._path, timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def list(self, capability: Capability | None = None) -> list[ProviderInstance]:
        with self._connect() as db:
            if capability is None:
                rows = db.execute(
                    "SELECT * FROM provider_instances ORDER BY capability, display_name"
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM provider_instances WHERE capability = ? ORDER BY display_name",
                    (capability.value,),
                ).fetchall()
        return [self._decode(row) for row in rows]

    def get(self, provider_id: str) -> ProviderInstance | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM provider_instances WHERE id = ?", (provider_id,)
            ).fetchone()
        return self._decode(row) if row is not None else None

    def save(self, value: ProviderInstance) -> None:
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if value.is_default:
                db.execute(
                    "UPDATE provider_instances SET is_default = 0 WHERE capability = ?",
                    (value.capability.value,),
                )
            db.execute(
                """INSERT INTO provider_instances VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET capability=excluded.capability, adapter_id=excluded.adapter_id,
                display_name=excluded.display_name, base_url=excluded.base_url, model=excluded.model,
                settings_json=excluded.settings_json, secret_envelope=excluded.secret_envelope,
                enabled=excluded.enabled, is_default=excluded.is_default, updated_at=excluded.updated_at""",
                (
                    value.id,
                    value.capability.value,
                    value.adapter_id,
                    value.display_name,
                    value.base_url,
                    value.model,
                    json.dumps(value.settings, separators=(",", ":")),
                    value.secret_envelope,
                    int(value.enabled),
                    int(value.is_default and value.enabled),
                    value.created_at.isoformat(),
                    value.updated_at.isoformat(),
                ),
            )

    def delete(self, provider_id: str) -> bool:
        with self._connect() as db:
            return (
                db.execute("DELETE FROM provider_instances WHERE id = ?", (provider_id,)).rowcount
                > 0
            )

    def get_default(self, capability: Capability) -> ProviderInstance | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM provider_instances WHERE capability = ? AND enabled = 1 AND is_default = 1",
                (capability.value,),
            ).fetchone()
        return self._decode(row) if row is not None else None

    @staticmethod
    def _decode(row: sqlite3.Row) -> ProviderInstance:
        return ProviderInstance(
            id=row["id"],
            capability=Capability(row["capability"]),
            adapter_id=row["adapter_id"],
            display_name=row["display_name"],
            base_url=row["base_url"],
            model=row["model"],
            settings=json.loads(row["settings_json"]),
            secret_envelope=row["secret_envelope"],
            enabled=bool(row["enabled"]),
            is_default=bool(row["is_default"]),
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )
