FROM python:3.10-slim

WORKDIR /app

# System deps required by opencv-python
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Remove any placeholder/empty model files baked into the image;
# the real weights are downloaded at runtime via MODEL_URL
RUN rm -f model.pth Convnext_weights.pth efficientnetv2_weights_aug.pth 2>/dev/null || true

EXPOSE 5000

CMD ["python", "app.py"]
