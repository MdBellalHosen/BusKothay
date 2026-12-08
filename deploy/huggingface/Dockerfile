# BusKothay demo server for a Hugging Face Space (Docker, free CPU).
# The deploy workflow (.github/workflows/deploy-hf.yml) copies this file and
# the code it needs into the Space; it is not built from the repository root.
FROM python:3.12-slim

# Spaces run the container as user 1000.
RUN useradd -m -u 1000 user
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    BUSKOTHAY_ROUTES_DIR=/app/data/routes \
    BUSKOTHAY_DATA_DIR=/tmp/buskothay \
    BUSKOTHAY_DEMO=1

WORKDIR /app/server
COPY --chown=user server/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user server/buskothay ./buskothay
COPY --chown=user simulator /app/simulator
COPY --chown=user data/routes /app/data/routes
COPY --chown=user ml/ride_model.json /app/ml/ride_model.json

USER user
EXPOSE 7860
# One worker: live bus state lives in this process's memory.
CMD ["uvicorn", "buskothay.api.main:app", "--host", "0.0.0.0", "--port", "7860"]
