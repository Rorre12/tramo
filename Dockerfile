# Tramo on the internet: the page, the readers and the bot in one process, with SQLite in a volume.
FROM python:3.14-slim
# Without these the threads keep much more memory than they use
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MALLOC_ARENA_MAX=2 MALLOC_TRIM_THRESHOLD_=131072
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY data data
COPY web web
COPY tramo tramo
CMD ["python", "-m", "tramo.server"]
