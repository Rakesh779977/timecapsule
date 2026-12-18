FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

COPY demo/checkout_service/requirements.txt /app/demo/checkout_service/requirements.txt
RUN pip install --no-cache-dir -r /app/demo/checkout_service/requirements.txt

COPY sdk/python /app/sdk/python
RUN pip install --no-cache-dir /app/sdk/python

COPY demo /app/demo

EXPOSE 8001

CMD ["uvicorn", "demo.checkout_service.app.main:app", "--host", "0.0.0.0", "--port", "8001"]
