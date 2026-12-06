# Build from the repository root:  docker build -f server/Dockerfile .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BUSKOTHAY_ROUTES_DIR=/app/data/routes \
    BUSKOTHAY_DATA_DIR=/app/data/runtime

WORKDIR /app/server
COPY server/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY server/buskothay ./buskothay
COPY data/routes /app/data/routes
COPY ml/ride_model.json /app/ml/ride_model.json

EXPOSE 8000
# One worker on purpose: live bus state lives in this process's memory.
CMD ["uvicorn", "buskothay.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
