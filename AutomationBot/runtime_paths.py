"""Paths and SQLite schema shared by the bot and offline maintenance tools."""
import os
from pathlib import Path
import sqlite3


PROJECT_ROOT = Path(__file__).resolve().parent
RUNTIME_ROOT = Path(os.environ.get("AUTOMATIONBOT_DATA_DIR") or PROJECT_ROOT).expanduser().resolve()
RUNTIME_ENV = RUNTIME_ROOT / ".env"
SCHEMA_VERSION = 1


def database_path(project_root=RUNTIME_ROOT) -> Path:
    root = Path(project_root).resolve()
    override = os.environ.get("AUTOMATIONBOT_DB_PATH", "").strip()
    if override:
        return (root / Path(override).expanduser()).resolve()
    local_appdata = os.environ.get("LOCALAPPDATA")
    if "onedrive" in str(root).lower() and local_appdata:
        # Preserve the database location used by previous Windows releases.
        return Path(local_appdata) / "AutomationBot_Data" / "automation_bot.db"
    return root / "automation_bot.db"


def initialize_runtime_database(connection: sqlite3.Connection) -> None:
    """Upgrade an existing, unversioned KV database without replacing rows."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            raise sqlite3.DatabaseError(f"SQLite schema version {version} requires a newer bot")
        if version == 0:
            connection.execute(
                """CREATE TABLE IF NOT EXISTS bot_kv_store (
                    store_key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )"""
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(bot_kv_store)")}
            if not {"store_key", "payload", "updated_at"} <= columns:
                raise sqlite3.DatabaseError("Unrecognized bot_kv_store columns")
            connection.execute("PRAGMA user_version = 1")
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
