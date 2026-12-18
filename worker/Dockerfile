FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend:/app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

COPY sdk/python /app/sdk/python
RUN pip install --no-cache-dir /app/sdk/python

COPY backend /app/backend
COPY demo /app/demo
COPY worker /app/worker

CMD ["python", "/app/worker/replay_worker.py"]
