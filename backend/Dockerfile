FROM python:3.12-slim

WORKDIR /app

# Install system packages required by Git integration and Python packages
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    && rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend source code
COPY backend ./backend

# Create persistent application directories
RUN mkdir -p /app/chroma_db /app/documents /app/projects /app/data

# Create non-root application user for unprivileged execution
RUN groupadd -g 10001 appuser && \
    useradd -u 10001 -g appuser -m -s /bin/bash appuser && \
    chown -R appuser:appuser /app

# Switch to non-root user
USER appuser

# Set runtime environment
ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1

# Backend port
EXPOSE 8000

# Start FastAPI
# --proxy-headers: trust Caddy's X-Forwarded-For / X-Forwarded-Proto (the backend port is not public),
# so login lockouts see the real client IP and session cookies are Secure over HTTPS.
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
