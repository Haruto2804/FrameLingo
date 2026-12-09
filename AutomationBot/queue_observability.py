"""Summarize queue failures and delays without external service calls."""

import time
from collections import Counter


def queue_metrics(items, now=None, *, late_after=1800, stuck_after=3600):
    now = time.time() if now is None else now
    failures = Counter()
    late = stuck = 0
    for item in items:
        status = item.get("status")
        due = item.get("scheduled_time") or item.get("created_at") or now
        if status == "pending" and now - due >= late_after:
            late += 1
        if status == "processing" and now - (item.get("processing_started_at") or now) >= stuck_after:
            stuck += 1
        for channel, target in (item.get("targets") or {}).items():
            if target.get("enabled", True) and target.get("status") in ("failed", "uncertain"):
                failures[channel] += 1
    return {"failed_by_channel": dict(failures), "late": late, "stuck": stuck}
