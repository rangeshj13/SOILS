FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.cache/hf FASTEMBED_CACHE_PATH=/app/.cache/fastembed

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Bake the multilingual embedding model (~470 MB) into the image so a cold start
# doesn't download it.
COPY app/config.py app/db.py app/models.py app/__init__.py app/
COPY app/services/__init__.py app/services/embeddings.py app/services/
RUN EMBEDDING_BACKEND=e5 DATABASE_URL=sqlite:// python -c "from app.services.embeddings import warm_up; warm_up()"

COPY . .

# Hosts like Render and Hugging Face Spaces pass the port in $PORT.
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
