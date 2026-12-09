"""Exercise maintenance and migration with a legacy snapshot in a temporary directory."""
from contextlib import closing
import json
import sqlite3
import time

import pytest

from runtime_health import read_health_marker, write_health_marker, clear_health_marker
from runtime_ops import capture, restore_to_empty_directory, verify, main
from runtime_paths import database_path, initialize_runtime_database, SCHEMA_VERSION


def test_restore_legacy_database_and_file_inventory(tmp_path, monkeypatch):
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setenv("AUTOMATIONBOT_DB_PATH", "state/live.db")
    source_db = database_path(project)
    source_db.parent.mkdir()
    source_path = project / "video.mp4"
    source_path.write_bytes(b"video data")
    queue = [{"queue_id": "kept", "video_path": "video.mp4", "poster_path": "missing.jpg"}]
    with closing(sqlite3.connect(source_db)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE bot_kv_store (store_key TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at REAL NOT NULL)")
        conn.execute("INSERT INTO bot_kv_store VALUES (?, ?, ?)", ("video_queue.json", json.dumps(queue), 12))
        conn.commit()
        (project / "video_queue.json").write_text("[]", encoding="utf-8")
        snapshot = tmp_path / "snapshot"
        manifest = capture(project, snapshot, "legacy-commit")
        assert manifest["sqlite_schema_version"] == 0
        assert manifest["state_comparison"]["video_queue.json"] == "sqlite_differs"
        assert manifest["media"] == [
            {"path": "missing.jpg", "size_bytes": None},
            {"path": "video.mp4", "size_bytes": len(b"video data")},
        ]

    restored = tmp_path / "restore-drill"
    assert restore_to_empty_directory(snapshot, restored) == manifest
    assert not (restored / "video.mp4").exists()
    with closing(sqlite3.connect(restored / "automation_bot.db")) as conn:
        initialize_runtime_database(conn)
        assert conn.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
        assert json.loads(conn.execute("SELECT payload FROM bot_kv_store").fetchone()[0]) == queue
    with closing(sqlite3.connect(source_db)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone() == (0,)
    assert verify(snapshot) == manifest


def test_restore_refuses_tampered_snapshot_and_nonempty_target(tmp_path, monkeypatch):
    monkeypatch.delenv("AUTOMATIONBOT_DB_PATH", raising=False)
    project = tmp_path / "project"
    project.mkdir()
    (project / "batch_state.json").write_text('{"status":"failed"}', encoding="utf-8")
    snapshot = tmp_path / "snapshot"
    capture(project, snapshot, "revision")
    with pytest.raises(ValueError, match="empty directory"):
        restore_to_empty_directory(snapshot, project)
    (snapshot / "batch_state.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="checksum mismatch"):
        verify(snapshot)


def test_only_fresh_health_marker_records_new_release(tmp_path):
    assert read_health_marker(tmp_path) is None
    started_at = time.time()
    write_health_marker(tmp_path)
    assert read_health_marker(tmp_path, after=started_at)
    assert main(["--project", str(tmp_path), "record-release", "abc123", "pm2",
                 "--after", str(time.time() + 1)]) == 1
    assert not (tmp_path / ".runtime" / "deployment.json").exists()
    assert main(["--project", str(tmp_path), "record-release", "abc123", "pm2",
                 "--after", str(started_at)]) == 0
    deployed = json.loads((tmp_path / ".runtime" / "deployment.json").read_text())
    assert (deployed["revision"], deployed["manager"]) == ("abc123", "pm2")
    clear_health_marker(tmp_path)
    assert read_health_marker(tmp_path) is None
