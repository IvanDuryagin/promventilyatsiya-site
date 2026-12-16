FROM python:3.11-slim

# Установка системных зависимостей для ifcopenshell (OpenCASCADE)
RUN apt-get update && apt-get install -y \
    libocct-foundation-7.6 \
    libocct-modeling-algorithms-7.6 \
    libocct-data-exchange-7.6 \
    libocct-visualization-7.6 \
    libgl1-mesa-glx \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "5000"]