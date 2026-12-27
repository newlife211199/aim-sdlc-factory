FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg fonts-noto-core libcairo2 libpango-1.0-0 libgdk-pixbuf-2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-optional.txt ./
RUN pip install --no-cache-dir -r requirements-optional.txt

COPY app ./app
COPY mcp_server ./mcp_server
COPY run.sh ./run.sh
RUN chmod +x ./run.sh && mkdir -p /app/data/projects

ENV VIDEO_FACTORY_HOST=0.0.0.0
ENV VIDEO_FACTORY_PORT=8765
EXPOSE 8765

CMD ["python3", "app/server.py", "--host", "0.0.0.0", "--port", "8765"]
