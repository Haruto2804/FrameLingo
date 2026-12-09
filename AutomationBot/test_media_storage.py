import os

from media_storage import identical_media, prune_temp_downloads


def test_cleanup_protects_queue_source_and_leaves_outside_files(tmp_path):
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    scheduled = downloads / "video_scheduled.mp4"
    temporary = downloads / "video_orphan.mp4"
    warehouse = tmp_path / "video_warehouse.mp4"
    for path in (scheduled, temporary, warehouse):
        path.write_bytes(b"media")
        os.utime(path, (1, 1))
    assert prune_temp_downloads(downloads, {scheduled}, now=100_000) == 1
    assert scheduled.is_file() and warehouse.is_file() and not temporary.exists()


def test_completed_cache_requires_independent_exact_copy(tmp_path):
    source, backup = tmp_path / "source.mp4", tmp_path / "backup.mp4"
    source.write_bytes(b"clip")
    backup.write_bytes(b"CLIP")
    assert not identical_media(source, source)
    assert not identical_media(source, backup)
    backup.write_bytes(b"clip")
    assert identical_media(source, backup)
