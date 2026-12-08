FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg curl ca-certificates unzip && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://deno.land/install.sh | DENO_INSTALL=/usr/local sh

RUN pip install --no-cache-dir -U "yt-dlp[default]" fastapi "uvicorn[standard]"

WORKDIR /app
COPY app.py index.html start.sh ./
RUN chmod +x start.sh

CMD ["./start.sh"]
