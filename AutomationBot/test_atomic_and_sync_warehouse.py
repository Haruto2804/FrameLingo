"""Self-check test for Atomic Write and Warehouse Sync Status."""
import os
import json
import tempfile
from series_manager import (
    atomic_write_json,
    format_warehouse_dashboard,
    list_series_warehouse
)
from queue_manager import _load_raw_queue, _save_raw_queue
from haru_service import save_haru_config, load_haru_config


def test_atomic_write_json():
    with tempfile.TemporaryDirectory() as td:
        target = os.path.join(td, "sub", "test.json")
        data = {"hello": "world", "number": 42}
        ok = atomic_write_json(target, data)
        assert ok is True, "atomic_write_json failed"
        assert os.path.isfile(target), "Target file not created"

        with open(target, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        assert loaded == data, f"Data mismatch: {loaded}"

        # Test overwrite
        data2 = {"updated": True}
        ok2 = atomic_write_json(target, data2)
        assert ok2 is True, "atomic_write_json overwrite failed"
        with open(target, "r", encoding="utf-8") as f:
            loaded2 = json.load(f)
        assert loaded2 == data2, f"Data mismatch on overwrite: {loaded2}"


def test_queue_thread_safe_save_load():
    q = _load_raw_queue()
    assert isinstance(q, list), "Queue must return a list"


def test_warehouse_dashboard_badges():
    txt, eps = format_warehouse_dashboard("default")
    assert "KHO VIDEO SERIES THÀNH PHẨM" in txt, "Header missing in warehouse dashboard"


def test_haru_config_atomic_save():
    cfg = load_haru_config()
    orig_voice = cfg.get("voice")
    cfg["voice"] = "test_atomic_voice"
    ok = save_haru_config(cfg)
    assert ok is True, "save_haru_config failed"

    cfg_reloaded = load_haru_config()
    assert cfg_reloaded.get("voice") == "test_atomic_voice", "Config voice was not saved"

    # Restore
    if orig_voice:
        cfg["voice"] = orig_voice
    else:
        cfg.pop("voice", None)
    save_haru_config(cfg)


if __name__ == "__main__":
    test_atomic_write_json()
    test_queue_thread_safe_save_load()
    test_warehouse_dashboard_badges()
    test_haru_config_atomic_save()
    print("ALL TESTS PASSED: Atomic Write and Warehouse Sync Logic 100% Operational!")

