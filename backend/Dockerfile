FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.lock .
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock
COPY migrations migrations
RUN mkdir -m 700 /gateway && mkdir /packages && chown 10001:10001 /packages /gateway
COPY *.py .
USER 10001:10001
CMD ["uvicorn", "app:app", "--no-access-log", "--host", "0.0.0.0", "--port", "8000"]
