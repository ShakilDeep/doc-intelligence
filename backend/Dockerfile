# Backend image: FastAPI document-intelligence API.
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# tesseract-ocr: local OCR engine for the OCR_ENGINE=auto/local fallback path.
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

EXPOSE 8000

# .env is mounted at the repo root one level up; DATABASE_URL/GROQ_API_KEY may also be
# injected as container env vars (real env wins over .env).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
