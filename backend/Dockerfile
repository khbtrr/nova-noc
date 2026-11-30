FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    iputils-ping \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml .
RUN pip install --no-cache-dir .

COPY . .

EXPOSE 8000
EXPOSE 5140/udp
EXPOSE 2055/udp

CMD ["sh", "-c", "python -m app.db_migrate && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1"]
