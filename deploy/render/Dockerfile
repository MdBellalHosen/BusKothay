# BusKothay demo server for Render's free web service (see render.yaml).
# Build context: the repository root.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    BUSKOTHAY_ROUTES_DIR=/app/data/routes \
    BUSKOTHAY_DATA_DIR=/tmp/buskothay

WORKDIR /app/server
COPY server/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY server/buskothay ./buskothay
COPY data/routes /app/data/routes
COPY ml/ride_model.json /app/ml/ride_model.json

# Render sets PORT. One worker: live bus state lives in this process's memory.
CMD ["sh", "-c", "uvicorn buskothay.api.main:app --host 0.0.0.0 --port ${PORT:-10000}"]
