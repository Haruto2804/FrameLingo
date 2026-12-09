"""Disk checks and safe cleanup for local video caches."""

import os
import hashlib
from pathlib import Path
import shutil
import time

GIB = 1024 ** 3


def download_fits(directory, size_bytes=0, *, reserve_bytes=GIB):
    path = Path(directory).resolve()
    while not path.exists() and path.parent != path:
        path = path.parent
    return shutil.disk_usage(path).free >= max(0, int(size_bytes or 0)) + reserve_bytes


def identical_media(source, archive):
    """Require matching content before allowing a completed cache copy to expire."""
    source, archive = Path(source), Path(archive)
    try:
        if source.samefile(archive) or source.stat().st_size <= 0 or source.stat().st_size != archive.stat().st_size:
            return False
        def digest(path):
            result = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 ** 2), b""):
                    result.update(chunk)
            return result.digest()
        return digest(source) == digest(archive)
    except OSError:
        return False


def prune_temp_downloads(directory, protected, *, under_pressure=False, now=None):
    root = Path(directory).resolve()
    allowed = Path(directory).absolute()
    if root != allowed or not root.is_dir():
        return 0
    pinned = {os.path.normcase(os.path.realpath(path)) for path in protected}
    now = time.time() if now is None else now
    patterns = (
        (("temp_*.mp4", "*.part", "*.tmp", "tiktok_post_error*.png", "preview_*_*.mp3", "crop_*.mp4", "concat_*.mp4"), 3600),
        (("video_*.mp4", "post_img_*.jpg", "poster_*.jpg", "auto_poster_*.jpg"), (2 if under_pressure else 12) * 3600),
    )
    removed = 0
    for globs, min_age in patterns:
        for glob in globs:
            for file in root.glob(glob):
                try:
                    if (file.is_symlink() or not file.is_file()
                            or os.path.normcase(str(file.resolve())) in pinned
                            or now - file.stat().st_mtime < min_age):
                        continue
                    file.unlink()
                    removed += 1
                except OSError:
                    continue
    return removed
