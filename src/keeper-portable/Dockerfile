# Build from repository root (required so shared src/core/prompts/ is bundled):
#   docker build -f src/keeper-portable/Dockerfile -t keeper-portable:latest .
FROM python:3.12-slim AS runtime
WORKDIR /app

COPY src/keeper-portable/requirements.txt ./src/keeper-portable/requirements.txt
RUN pip install --no-cache-dir -r src/keeper-portable/requirements.txt gunicorn

COPY src/core/prompts ./src/core/prompts
COPY src/keeper-portable/src ./src/keeper-portable/src
COPY src/keeper-portable/run.py ./src/keeper-portable/run.py

WORKDIR /app/src/keeper-portable
ENV PYTHONPATH=/app/src/keeper-portable/src
ENV PORT=3000
ENV KEEPER_STAGING_DB=/data/keeper-staging.db
RUN mkdir -p /data

EXPOSE 3000

CMD ["gunicorn", "--bind", "0.0.0.0:3000", "--workers", "2", "--timeout", "120", "run:create_flask_app()"]
