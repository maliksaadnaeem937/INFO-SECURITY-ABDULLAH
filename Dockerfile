FROM node:24-bookworm-slim AS runtime-base

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv ca-certificates \
    && rm -rf /var/lib/apt/lists/*

FROM runtime-base AS frontend-build
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,id=student-attendance-npm,target=/root/.npm,sharing=locked npm ci --prefer-offline --no-audit --no-fund
COPY frontend/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build -- --webpack

FROM runtime-base
WORKDIR /app
COPY backend/requirements.txt /app/backend/requirements.txt
RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir -r /app/backend/requirements.txt \
    && mkdir -p /data \
    && chown node:node /data
COPY backend/main.py /app/backend/main.py
COPY --from=frontend-build /build/.next/standalone /app/frontend
COPY --from=frontend-build /build/.next/static /app/frontend/.next/static
COPY scripts/start.sh /app/start.sh
ENV ATTENDANCE_DATA=/data PYTHONDONTWRITEBYTECODE=1 HOSTNAME=0.0.0.0 PORT=3000
USER node
EXPOSE 3000
CMD ["bash", "/app/start.sh"]
