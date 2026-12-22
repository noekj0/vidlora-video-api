FROM node:22-bookworm-slim AS node-runtime
FROM python:3.12-slim-bookworm

COPY --from=node-runtime /usr/local/bin/node /usr/local/bin/node
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py ./app.py
COPY web ./web
RUN useradd --uid 10001 --create-home vidlora \
    && mkdir -p /tmp/vidlora \
    && chown -R vidlora:vidlora /app /tmp/vidlora
USER vidlora
ENV TMPDIR=/tmp/vidlora
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --proxy-headers"]
