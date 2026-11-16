# Local resume tailor API. Nothing here talks to a hosted service: the image
# exists so the tool can be run on a machine without Python, Node and
# LibreOffice installed. LibreOffice is required for the PDF and page count.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SOFFICE_BIN=/usr/bin/soffice \
    TAILOR_OUT_DIR=/app/out/applications

# LibreOffice (headless writer) + a font package so page counts are stable.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libreoffice-writer fonts-liberation nodejs npm \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt package.json package-lock.json ./
RUN python -m pip install -r requirements.txt && npm ci --omit=dev

COPY . .

# One-time model download at build time; runtime stays offline.
RUN python -m tailor models --download

EXPOSE 8000

# 0.0.0.0 inside the container is reachable only through the published port.
# Do not publish it beyond your own machine.
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
