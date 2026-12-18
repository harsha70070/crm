FROM python:3.12-slim-bookworm
# Azure Speech SDK needs these system libraries
RUN apt-get update && apt-get install -y --no-install-recommends libssl3 ca-certificates libasound2 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
# Cloud hosts (Render, Railway, Cloud Run...) pass the port in $PORT
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
