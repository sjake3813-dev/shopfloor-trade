FROM python:3.12-slim

# OCR for scanned paperwork (English + French, Avonbrook's Québec suppliers)
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-fra tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY web ./web
# Seed data: the company folder, extracted text and finished analyses. Copied to the volume on first boot.
COPY data/avonbrook-raw ./seed/avonbrook-raw
COPY data/cache ./seed/cache
COPY data/store ./seed/store

ENV SFR_DATA=/data SFR_RAW=/data/avonbrook-raw PYTHONUNBUFFERED=1
EXPOSE 8080
# First boot copies everything. Later deploys add new files without overwriting anything already on the volume
# (scans, the live corpus with scanned documents, decisions, the egress log). The one exception: AI result files
# (ai_*.json) shipped in the image replace older copies, so a fresh run reaches the live site.
CMD ["sh", "-c", "mkdir -p /data/avonbrook-raw /data/cache /data/store && cp -rn /srv/seed/avonbrook-raw/. /data/avonbrook-raw/ && cp -rn /srv/seed/cache/. /data/cache/ && cp -f /srv/seed/cache/ai_*.json /data/cache/ && cp -rn /srv/seed/store/. /data/store/ && exec uvicorn app.server:app --host 0.0.0.0 --port 8080 --app-dir /srv"]
