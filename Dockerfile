FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    YOLO_CONFIG_DIR=/tmp/Ultralytics \
    TORCH_HOME=/tmp/torch \
    PRODUCTION=true

# System libraries required by OpenCV & Pillow
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies (CPU-only PyTorch keeps image small & fast for Render)
COPY requirements.txt .
RUN pip install --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt
RUN pip uninstall -y opencv-python || true
RUN pip install --no-cache-dir --no-deps --force-reinstall opencv-python-headless

# Copy application code and model checkpoint
COPY backend ./backend

EXPOSE 8000

CMD ["sh", "-c", "gunicorn -w 1 -k uvicorn.workers.UvicornWorker backend:app --bind 0.0.0.0:${PORT:-8000} --chdir backend --timeout 120"]
