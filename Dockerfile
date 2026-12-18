FROM python:3.12-slim

# FFmpeg makes the MP3s
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY swarify.py .

EXPOSE 5000
# Port comes from $PORT (hosts like Render set it), default 5000
CMD ["python", "swarify.py", "--web", "--host", "0.0.0.0"]
