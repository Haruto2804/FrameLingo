#!/usr/bin/env bash
set -euo pipefail

export COMPOSE_PROJECT_NAME="${COMPOSE_PROJECT_NAME:-dichvideo-smoke}"
export HARUAI_PORT="${HARUAI_PORT:-44000}"

docker compose config --quiet
docker compose build haru-ai
docker compose build automation-bot
docker compose up -d --wait --wait-timeout 120 haru-ai
curl --fail --silent --show-error "http://127.0.0.1:$HARUAI_PORT/api/health"
printf '\n'

docker compose exec -T haru-ai sh -eu <<'CONTAINER'
python -c 'import cv2, faster_whisper, rapidocr_onnxruntime, sherpa_onnx, yt_dlp; from capcut_tts_api import CapCutClient'
work=$(mktemp -d)
output=/app/backend/public/outputs/docker-smoke
ffmpeg -hide_banner -loglevel error \
  -f lavfi -i 'color=s=320x240:r=25:color=blue' \
  -f lavfi -i 'anullsrc=r=44100:cl=mono' \
  -t 2 -c:v libx264 -pix_fmt yuv420p -c:a aac "$work/input.mp4"
python -m worker.cli --source "$work/input.mp4" --render-mode sub_only \
  --custom-segments '[{"id":1,"start":0,"end":1.8,"original_text":"Xin chào","translated_text":"Xin chào"}]' \
  --disable-gemini --no-ocr --no-blur --out "$output.mp4"
test -s "$output.mp4"
test -s "$output.srt"
ffprobe -v error "$output.mp4"
CONTAINER

docker compose run --rm --no-deps -T automation-bot python - <<'PY'
import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import aiohttp
from bot import app
from haru_service import _fetch_haru_output, check_haru_worker_health
from playwright.sync_api import sync_playwright
from runtime_paths import RUNTIME_ROOT


async def check_media_delivery():
    health = await check_haru_worker_health()
    assert health["online"], health
    async with aiohttp.ClientSession() as session:
        with TemporaryDirectory() as directory:
            result = Path(directory) / "result.mp4"
            await _fetch_haru_output(session, health["api_url"], "/outputs/docker-smoke.mp4", str(result))
            assert result.stat().st_size > 0


assert os.getuid() != 0
asyncio.run(check_media_delivery())
assert RUNTIME_ROOT.is_dir() and os.access(RUNTIME_ROOT, os.W_OK)
assert app.workdir == RUNTIME_ROOT
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(headless=True)
    assert browser.new_page().url == "about:blank"
    browser.close()
PY
