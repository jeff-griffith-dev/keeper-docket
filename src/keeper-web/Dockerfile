# Build from repository root:
#   docker build -f src/keeper-web/Dockerfile -t keeper-web:latest .
FROM python:3.12-slim AS runtime
WORKDIR /app

COPY src/keeper-web/server/requirements.txt ./server/requirements.txt
RUN pip install --no-cache-dir -r server/requirements.txt gunicorn

COPY src/keeper-web/server ./server
COPY src/keeper-web/src ./src

WORKDIR /app/server
ENV PORT=3001

EXPOSE 3001

CMD ["gunicorn", "--bind", "0.0.0.0:3001", "--workers", "2", "--timeout", "120", "app:app"]
