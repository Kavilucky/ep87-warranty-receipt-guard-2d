FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-rus tzdata && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir opencv-python-headless==4.11.0.86 "psycopg[binary]==3.2.9"
COPY core.py ocr.py store.py bot.py service.py demo_client.py ./
USER 10001
CMD ["python", "service.py"]
