"""Queue regressions isolated from the user's DB, files, accounts and network."""
import json
import sqlite3
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

import queue_manager as queue


@pytest.fixture
def store(tmp_path, monkeypatch):
    db_path = tmp_path / "queue.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE bot_kv_store (store_key TEXT PRIMARY KEY, payload TEXT NOT NULL, updated_at REAL NOT NULL)")
    monkeypatch.setattr(queue, "_open_queue_database", lambda: sqlite3.connect(db_path, timeout=10))
    monkeypatch.setattr(queue, "QUEUE_FILE", str(tmp_path / "video_queue.json"))
    monkeypatch.setattr(queue, "BASE_DIR", str(tmp_path))
    return db_path


def enqueue(episode=1, path="video.mp4"):
    return queue.add_video_to_queue(episode, f"Episode {episode}", path, scheduled_time=100)


def test_simultaneous_enqueues_keep_every_job_with_unique_ids(store, monkeypatch):
    monkeypatch.setattr(queue.time, "time", lambda: 1234567890)
    with ThreadPoolExecutor(max_workers=8) as pool:
        items = list(pool.map(lambda _: enqueue(), range(32)))
    assert len({item["queue_id"] for item in items}) == 32
    assert len(queue.list_video_queue()) == 32


def test_batch_replay_reuses_original_queue_item(store):
    def schedule(timestamp):
        return queue.add_video_to_queue(1, "Episode", "video.mp4", scheduled_time=timestamp,
                                        idempotency_key="batch:a:0")

    with ThreadPoolExecutor(max_workers=4) as pool:
        entries = list(pool.map(schedule, range(100, 110)))
    assert len({item["queue_id"] for item in entries}) == 1
    assert len({item["scheduled_time"] for item in entries}) == 1
    assert len(queue.list_video_queue()) == 1


def test_scheduled_post_coalesces_same_source_in_same_chat(store, tmp_path):
    source = tmp_path / "clip.mp4"
    source.write_bytes(b"clip")
    post = {"video_path": str(source), "episode": 7, "series_id": "series"}
    first = queue.enqueue_post_data(post, chat_id=42, scheduled_time=100)
    duplicate = queue.enqueue_post_data(post, chat_id=42, scheduled_time=200)
    separate = queue.enqueue_post_data(post, chat_id=43, scheduled_time=200)
    assert duplicate == first
    assert separate["queue_id"] != first["queue_id"]
    assert len(queue.list_video_queue()) == 2


def test_batch_key_survives_coalescing_then_publication(store):
    post = {"video_path": "clip.mp4", "episode": 7, "series_id": "series"}
    original = queue.enqueue_post_data(post, chat_id=42, scheduled_time=100)
    merged = queue.enqueue_post_data(post, chat_id=42, scheduled_time=200, idempotency_key="batch:a:7")
    assert merged["queue_id"] == original["queue_id"]
    queue.update_video_queue_item(original["queue_id"], {"status": "completed"})
    replay = queue.enqueue_post_data(post, chat_id=42, scheduled_time=300, idempotency_key="batch:a:7")
    assert replay["queue_id"] == original["queue_id"]
    assert queue.list_video_queue() == []


def test_two_processes_do_not_overwrite_each_others_jobs(store):
    script = """
import sqlite3, sys
import queue_manager as queue
queue.QUEUE_FILE = sys.argv[2]
queue._open_queue_database = lambda: sqlite3.connect(sys.argv[1], timeout=10)
for ep in range(10):
    queue.add_video_to_queue(ep, 'episode', 'video.mp4')
"""
    processes = [subprocess.Popen([sys.executable, "-c", script, str(store), queue.QUEUE_FILE],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for _ in range(2)]
    for process in processes:
        stdout, stderr = process.communicate(timeout=30)
        assert process.returncode == 0, stdout + stderr
    assert len(queue.list_video_queue()) == 20
    with open(queue.QUEUE_FILE, encoding="utf-8") as f:
        assert len(json.load(f)) == 20


def test_concurrent_updates_do_not_drop_other_changes(store):
    items = [enqueue(ep) for ep in range(12)]
    barrier = threading.Barrier(len(items))

    def update(item):
        barrier.wait()
        return queue.update_video_queue_item(item["queue_id"], {"title": "updated"})

    with ThreadPoolExecutor(max_workers=len(items)) as pool:
        assert all(pool.map(update, items))
    assert all(item["title"] == "updated" for item in queue.list_video_queue())


def test_empty_database_does_not_resurrect_stale_json(store):
    item = enqueue()
    queue.clear_all_video_queue()
    with open(queue.QUEUE_FILE, "w", encoding="utf-8") as f:
        json.dump([item], f)
    assert queue._load_raw_queue() == []


def test_mirror_failure_does_not_undo_committed_enqueue(store, monkeypatch):
    def blocked(*args):
        raise PermissionError("OneDrive is locking the mirror")

    monkeypatch.setattr(queue, "_write_json_snapshot", blocked)
    item = enqueue()
    assert queue.get_video_queue_item(item["queue_id"]) == item


def block_database_writes(db_path):
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TRIGGER fail_write BEFORE INSERT ON bot_kv_store BEGIN SELECT RAISE(FAIL, 'disk full'); END")


def test_database_write_failure_is_explicit_and_preserves_queue(store):
    item = enqueue()
    block_database_writes(store)
    with pytest.raises(queue.QueueStorageError):
        enqueue(2)
    assert queue.list_video_queue() == [item]
    with open(queue.QUEUE_FILE, encoding="utf-8") as f:
        assert json.load(f) == [item]


def test_corrupt_legacy_files_are_not_replaced_with_empty_queue(store):
    for path in (queue.QUEUE_FILE, queue.QUEUE_FILE + ".bak"):
        with open(path, "w", encoding="utf-8") as f:
            f.write("{broken")
    with pytest.raises(queue.QueueStorageError):
        enqueue()
    with sqlite3.connect(store) as conn:
        assert conn.execute("SELECT COUNT(*) FROM bot_kv_store").fetchone()[0] == 0


def test_valid_backup_is_imported_when_legacy_main_is_corrupt(store):
    legacy = [{"queue_id": "legacy", "status": "pending", "scheduled_time": 100}]
    with open(queue.QUEUE_FILE, "w", encoding="utf-8") as f:
        f.write("{broken")
    with open(queue.QUEUE_FILE + ".bak", "w", encoding="utf-8") as f:
        json.dump(legacy, f)
    assert queue._load_raw_queue() == legacy
    with open(queue.QUEUE_FILE, encoding="utf-8") as f:
        assert json.load(f) == legacy


def test_corrupt_database_does_not_fall_back_to_stale_json(store):
    enqueue()
    with sqlite3.connect(store) as conn:
        conn.execute("UPDATE bot_kv_store SET payload = '{broken'")
    with pytest.raises(queue.QueueStorageError):
        queue.list_video_queue()


def test_only_one_worker_can_claim_a_job(store):
    item = enqueue()
    with ThreadPoolExecutor(max_workers=8) as pool:
        claimed = list(pool.map(lambda _: queue.claim_video_queue_item(item["queue_id"]), range(16)))
    assert sum(result is not None for result in claimed) == 1
    assert queue.get_video_queue_item(item["queue_id"])["attempts"] == 1
    assert queue.get_due_video_items(now_ts=200) == []


def test_interrupted_job_is_visible_and_requires_review(store):
    item = enqueue()
    targets = item["targets"]
    targets["facebook"].update(status="completed", result="https://example.test/post")
    targets["youtube"]["status"] = "processing"
    queue.update_video_queue_item(item["queue_id"], {"targets": targets})
    queue.claim_video_queue_item(item["queue_id"])
    assert queue.recover_interrupted_queue_items() == 1
    restored = queue.list_video_queue()[0]
    assert restored["status"] == "failed"
    assert restored["targets"]["facebook"]["status"] == "completed"
    assert restored["targets"]["youtube"]["status"] == "uncertain"
    assert queue.get_due_video_items(now_ts=200) == []
    assert queue.recover_interrupted_queue_items() == 0


def test_completed_history_and_files_stay_accessible(store, tmp_path):
    video = tmp_path / "video.mp4"
    video.write_bytes(b"video")
    item = enqueue(path=str(video))
    queue.set_queue_item_status(item["queue_id"], "completed")
    assert queue.list_video_queue() == []
    assert len(queue.list_video_queue(include_completed=True)) == 1
    assert str(video) in queue.get_protected_queue_paths()


def test_removal_keeps_shared_temp_video_and_warehouse_file(store, tmp_path):
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    video = downloads / "shared.mp4"
    video.write_bytes(b"video")
    first = enqueue(path=str(video))
    second = enqueue(2, path=str(video))
    assert queue.remove_video_queue_item(first["queue_id"], delete_file=True)
    assert video.exists()
    assert queue.remove_video_queue_item(second["queue_id"])
    assert video.exists()
    warehouse = tmp_path / "series_data" / "video.mp4"
    warehouse.parent.mkdir()
    warehouse.write_bytes(b"permanent")
    archived = enqueue(path=str(warehouse))
    assert queue.remove_video_queue_item(archived["queue_id"], delete_file=True)
    assert warehouse.exists()


def test_failed_removal_never_deletes_video(store, tmp_path):
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    video = downloads / "video.mp4"
    video.write_bytes(b"video")
    item = enqueue(path=str(video))
    block_database_writes(store)
    with pytest.raises(queue.QueueStorageError):
        queue.remove_video_queue_item(item["queue_id"], delete_file=True)
    assert video.exists()
    assert queue.get_video_queue_item(item["queue_id"]) is not None


def test_clear_and_remove_do_not_delete_an_active_upload(store, tmp_path):
    video = tmp_path / "video.mp4"
    video.write_bytes(b"video")
    item = enqueue(path=str(video))
    queue.claim_video_queue_item(item["queue_id"])
    enqueue(2)
    assert not queue.remove_video_queue_item(item["queue_id"], delete_file=True)
    assert queue.clear_all_video_queue(delete_files=True) == 1
    assert queue.list_video_queue()[0]["queue_id"] == item["queue_id"]
    assert video.exists()
