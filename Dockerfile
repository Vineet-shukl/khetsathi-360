# Universal production container for KhetSathi 360
# 100% Compatible with Hugging Face Spaces (Port 7860, UID 1000), Render, Koyeb, and Cloud Run
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ENABLE_ML_RESIDUAL=true \
    PORT=7860

# Install python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application logic, pre-trained model artifacts, runtime KB, and frontend
COPY app/ ./app/
COPY artifacts/ ./artifacts/
COPY certs/supabase-ca.crt ./certs/supabase-ca.crt
COPY frontend/ ./frontend/
RUN mkdir -p ./data
COPY data/symptom_knowledge_base.json ./data/symptom_knowledge_base.json

# Create non-root user (UID 1000) required by Hugging Face Spaces
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
USER appuser

# Expose ports (7860 for Hugging Face Spaces, 8000 for standard)
EXPOSE 7860 8000

# Process-only health check keeps database/provider outages from causing restart loops
HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"7860\")}/api/v1/liveness', timeout=4)" || exit 1

# Start uvicorn with dynamic port detection (defaults to 7860 for Hugging Face)
CMD ["sh", "-c", "uvicorn app.api:app --host 0.0.0.0 --port ${PORT:-7860}"]
