"""Offline inspection, backup verification, and restoration to an empty directory."""
import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import sys
import time

from runtime_health import read_health_marker
from runtime_paths import RUNTIME_ROOT, database_path


MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
MEDIA_FIELDS = ("video_path", "poster_path", "output_video")
STATE_KEYS = ("video_queue.json", "batch_state.json", "pending_posts_state.json")
RUNTIME_FILES = (
    "video_queue.json", "batch_state.json", "queue_schedule_config.json",
    "pending_posts_state.json", "retry_link_cache.json",
    "series_vault.json", "series_characters.json", "templates.json", "haru_config.json",
    "tiktok_cookies.json", "series_data/active_series.json",
    "data/voices.json", "data/voice_previews_cache.json",
)


def backup_directory() -> Path:
    value = os.environ.get("AUTOMATIONBOT_BACKUP_DIR")
    return Path(value).expanduser().resolve() if value else Path.home() / ".vps_backup" / "AutomationBot"


def open_read_only(path: Path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)


def read_json_file(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def database_states(path: Path):
    if not path.is_file():
        return {}, None
    with closing(open_read_only(path)) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if conn.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("SQLite quick_check failed")
        rows = conn.execute(
            "SELECT store_key,payload FROM bot_kv_store WHERE store_key IN (?, ?, ?)",
            STATE_KEYS,
        )
        return {key: json.loads(value) for key, value in rows}, version


def state_comparison(states, root: Path):
    """Compare mirrors without printing captions, paths, tokens, or payloads."""
    results = {}
    for key in STATE_KEYS:
        sqlite_value = states.get(key)
        mirror = read_json_file(root / key)
        if sqlite_value is None:
            results[key] = "legacy_json" if mirror is not None else "missing"
        elif mirror is None:
            results[key] = "sqlite_only"
        else:
            results[key] = "match" if sqlite_value == mirror else "sqlite_differs"
    return results


def media_inventory(states, root: Path):
    raw_queue = states.get("video_queue.json", read_json_file(root / "video_queue.json"))
    raw_batch = states.get("batch_state.json", read_json_file(root / "batch_state.json"))
    raw_pending = states.get("pending_posts_state.json", read_json_file(root / "pending_posts_state.json"))
    items = list(raw_queue) if isinstance(raw_queue, list) else []
    batch_items = raw_batch.get("items", []) if isinstance(raw_batch, dict) else []
    if isinstance(batch_items, list):
        items.extend(batch_items)
    if isinstance(raw_pending, dict):
        items.extend(raw_pending.values())
    files = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        for field in MEDIA_FIELDS:
            value = item.get(field)
            if not isinstance(value, str) or not value:
                continue
            path = (root / value).resolve()
            key = str(path.relative_to(root)) if path.is_relative_to(root) else str(path)
            if key in files:
                continue
            try:
                size = path.stat().st_size if path.is_file() else None
            except OSError:
                size = None
            files[key] = {"path": key, "size_bytes": size}
    return sorted(files.values(), key=lambda entry: entry["path"])


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json_atomic(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    try:
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def capture(project_root: Path, snapshot: Path, revision: str):
    root = project_root.resolve()
    source_path = database_path(root)
    if snapshot.is_symlink() or (snapshot.exists() and (
        not snapshot.is_dir() or any(snapshot.iterdir())
    )):
        raise ValueError("Choose a new or empty directory for backup")
    snapshot.mkdir(mode=0o700, parents=True, exist_ok=True)
    relative_files = [name for file in RUNTIME_FILES for name in (file, file + ".bak")]
    relative_files.extend(path.relative_to(root).as_posix() for path in (root / ".haru_jobs").glob("*.json"))
    for relative in relative_files:
        source = checked_path(root, relative)
        target = checked_path(snapshot, relative)
        if source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    db_copy = snapshot / "automation_bot.db"
    if source_path.is_file():
        if source_path.resolve() == db_copy.resolve() or db_copy.exists():
            raise ValueError("Backup database destination must be unused")
        with closing(open_read_only(source_path)) as source, closing(sqlite3.connect(db_copy)) as target:
            source.backup(target)
    states, schema = database_states(db_copy)
    files = {}
    for path in sorted(snapshot.rglob("*")):
        if path.is_symlink():
            raise ValueError("Backup contains an unexpected symlink")
        if path.is_file() and path.name != MANIFEST_NAME:
            files[path.relative_to(snapshot).as_posix()] = sha256_file(path)
    manifest = {
        "manifest_version": MANIFEST_VERSION,
        "sqlite_schema_version": schema,
        "created_at": int(time.time()),
        "revision": revision,
        "state_comparison": state_comparison(states, snapshot),
        "files": files,
        "media": media_inventory(states, root),
    }
    write_json_atomic(snapshot / MANIFEST_NAME, manifest)
    return manifest


def checked_path(root: Path, relative: str) -> Path:
    if not isinstance(relative, str):
        raise ValueError("Invalid path in snapshot manifest")
    path = PurePosixPath(relative)
    if (not path.parts or path.is_absolute() or ".." in path.parts
            or "\\" in relative or ":" in relative):
        raise ValueError("Invalid path in snapshot manifest")
    candidate = root.joinpath(*path.parts)
    if not candidate.resolve().is_relative_to(root.resolve()):
        raise ValueError("Snapshot path escapes its root")
    return candidate


def verify(snapshot: Path):
    manifest = read_json_file(snapshot / MANIFEST_NAME)
    if not isinstance(manifest, dict) or manifest.get("manifest_version") != MANIFEST_VERSION:
        raise ValueError("Unrecognized snapshot manifest")
    files = manifest.get("files")
    if not isinstance(files, dict):
        raise ValueError("Snapshot has no file checksums")
    for relative, expected in files.items():
        path = checked_path(snapshot, relative)
        if not path.is_file() or sha256_file(path) != expected:
            raise ValueError(f"Snapshot checksum mismatch for {relative}")
    db_copy = snapshot / "automation_bot.db"
    if db_copy.exists() and "automation_bot.db" not in files:
        raise ValueError("Snapshot database is not in the manifest")
    states, schema = database_states(db_copy)
    if schema != manifest.get("sqlite_schema_version"):
        raise ValueError("Snapshot SQLite schema version mismatch")
    if state_comparison(states, snapshot) != manifest.get("state_comparison"):
        raise ValueError("Snapshot SQLite and JSON comparison has changed")
    return manifest


def restore_to_empty_directory(snapshot: Path, destination: Path):
    manifest = verify(snapshot)
    if destination.is_symlink() or (destination.exists() and (
        not destination.is_dir() or any(destination.iterdir())
    )):
        raise ValueError("Choose a new or empty directory for restore")
    if destination.resolve().is_relative_to(snapshot.resolve()):
        raise ValueError("Restore destination must be outside the snapshot")
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    for relative in (*manifest["files"], MANIFEST_NAME):
        source = checked_path(snapshot, relative)
        target = checked_path(destination, relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        with source.open("rb") as reader, target.open("xb") as writer:
            shutil.copyfileobj(reader, writer)
    return verify(destination)


def backup_warnings():
    root = backup_directory()
    if not root.is_dir() and not os.environ.get("AUTOMATIONBOT_BACKUP_DIR"):
        return []
    try:
        free_bytes = shutil.disk_usage(root).free
        total_bytes = sum(
            entry.stat().st_size for entry in root.glob("update.*/**/*")
            if entry.is_file() and not entry.is_symlink()
        )
    except OSError:
        return ["⚠️ Không đọc được dung lượng thư mục sao lưu AutomationBot."]
    if free_bytes < 2 * 1024**3:
        return [
            f"⚠️ Ổ đĩa sao lưu còn {free_bytes / 1024**3:.1f} GB trống. "
            f"Các bản sao lưu AutomationBot đang dùng {total_bytes / 1024**3:.1f} GB."
        ]
    return []


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=RUNTIME_ROOT)
    actions = parser.add_subparsers(dest="action", required=True)
    command = actions.add_parser("capture")
    command.add_argument("snapshot", type=Path)
    command.add_argument("--revision", default="unknown")
    command = actions.add_parser("verify")
    command.add_argument("snapshot", type=Path)
    command = actions.add_parser("restore")
    command.add_argument("snapshot", type=Path)
    command.add_argument("destination", type=Path)
    command = actions.add_parser("health")
    command.add_argument("--after", type=float, default=0)
    command = actions.add_parser("record-release")
    command.add_argument("revision")
    command.add_argument("manager", choices=["pm2", "docker", "direct"])
    command.add_argument("--after", type=float, default=0)
    actions.add_parser("backup-status")
    actions.add_parser("list-runtime-files")
    args = parser.parse_args(argv)
    try:
        if args.action == "capture":
            capture(args.project, args.snapshot, args.revision)
        elif args.action in ("verify", "restore"):
            manifest = (verify(args.snapshot) if args.action == "verify"
                        else restore_to_empty_directory(args.snapshot, args.destination))
            print(json.dumps({
                "revision": manifest.get("revision"),
                "sqlite_schema_version": manifest.get("sqlite_schema_version"),
                "state_comparison": manifest.get("state_comparison"),
                "files_verified": len(manifest["files"]),
                "media_files_listed": len(manifest.get("media", [])),
            }))
        elif args.action in ("health", "record-release"):
            marker = read_health_marker(args.project, after=args.after)
            if marker is None:
                return 1
            if args.action == "record-release":
                write_json_atomic(args.project / ".runtime" / "deployment.json", {
                    **marker, "revision": args.revision, "manager": args.manager,
                })
        elif args.action == "list-runtime-files":
            print("\n".join(RUNTIME_FILES))
        else:
            print("\n".join(backup_warnings()) or "OK")
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"Maintenance failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
