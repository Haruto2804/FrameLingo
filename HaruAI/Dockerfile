FROM node:24-bookworm-slim AS backend-builder

WORKDIR /build
COPY backend/package.json backend/package-lock.json ./
RUN npm ci
COPY backend/tsconfig.json ./
COPY backend/src ./src
RUN npm run build && npm prune --omit=dev

FROM python:3.11-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONUTF8=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    NODE_ENV=production \
    HARU_CONFIG_DIR=/app/backend/data \
    HARU_CACHE_DIR=/var/lib/haru/checkpoints \
    HF_HOME=/var/lib/haru/huggingface \
    XDG_CACHE_HOME=/var/lib/haru/cache \
    HF_ENDPOINT=https://huggingface.co \
    TZ=Asia/Ho_Chi_Minh

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates ffmpeg fontconfig fonts-dejavu-core fonts-noto-cjk \
        libgl1 libglib2.0-0 libgomp1 libsndfile1 tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home --no-log-init haruai \
    && install -d -o 10001 -g 10001 /app/backend/data /app/backend/public /var/lib/haru

WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
ARG HARU_VIENEU=0
RUN if [ "$HARU_VIENEU" = "1" ]; then \
        python -m pip install --no-cache-dir 'vieneu==3.8.3'; \
    fi

COPY --from=backend-builder /usr/local/bin/node /usr/local/bin/node
COPY --from=backend-builder /build/dist ./backend/dist
COPY --from=backend-builder /build/node_modules ./backend/node_modules
COPY worker ./worker

WORKDIR /app/backend
USER 10001:10001
EXPOSE 4000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=4 \
    CMD ["node", "-e", "fetch('http://127.0.0.1:'+(process.env.PORT||4000)+'/api/health').then(r=>{if(!r.ok)process.exit(1)}).catch(()=>process.exit(1))"]
CMD ["node", "dist/server.js"]
