"""Write a local readiness marker after Telegram has started successfully."""
import json
import os
from pathlib import Path
import tempfile
import time

from runtime_paths import RUNTIME_ROOT


def marker_path(project_root=RUNTIME_ROOT):
    return Path(project_root) / ".runtime" / "health.json"


def write_health_marker(project_root=RUNTIME_ROOT):
    path = marker_path(project_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temp = Path(handle.name)
            json.dump({"pid": os.getpid(), "ready_at": time.time()}, handle)
        # The deployment shell may use a different UID from a Docker worker.
        temp.chmod(0o644)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def clear_health_marker(project_root=RUNTIME_ROOT):
    marker_path(project_root).unlink(missing_ok=True)


def read_health_marker(project_root=RUNTIME_ROOT, *, after=0):
    try:
        data = json.loads(marker_path(project_root).read_text(encoding="utf-8"))
        if int(data["pid"]) > 0 and float(data["ready_at"]) >= after:
            return data
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None
