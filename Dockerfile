FROM python:3.11-slim

# ffmpeg is required by yt-dlp for merging separate video/audio streams
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p downloads temp

ENV PORT=5000
ENV HOST=0.0.0.0
EXPOSE 5000

CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "3", "--threads", "4", "--timeout", "3600", "wsgi:app"]
