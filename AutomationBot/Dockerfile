FROM python:3.11-slim-bookworm AS dependencies

WORKDIR /build
COPY requirements.txt ./
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libc6-dev \
    && python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt \
    && rm -rf /var/lib/apt/lists/*

FROM python:3.11-slim-bookworm

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    TZ=Asia/Ho_Chi_Minh

COPY --from=dependencies /opt/venv /opt/venv
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl ffmpeg fontconfig tzdata \
    && python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* /root/.cache \
    && useradd --uid 10001 --create-home --no-log-init automationbot \
    && install -d -o 10001 -g 10001 /var/lib/automationbot

WORKDIR /app
COPY *.py ./
COPY data/voices.json ./data/voices.json
COPY skills ./skills
COPY fonts /usr/local/share/fonts/automationbot
RUN fc-cache -f

ENV AUTOMATIONBOT_DATA_DIR=/var/lib/automationbot
USER 10001:10001
CMD ["python", "/app/bot.py"]
