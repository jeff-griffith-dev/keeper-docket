# Build from repository root:
#   docker build -f src/docket-portable/Dockerfile -t docket-portable:latest .
FROM python:3.12-slim AS runtime
WORKDIR /app

COPY src/docket-portable/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY src/docket-portable/src ./src
COPY src/docket-portable/run.py ./run.py

ENV PYTHONPATH=/app/src
ENV PORT=57528
ENV DOCKET_ENV=Development
ENV DATABASE_URL=sqlite:////data/docket-portable.db
RUN mkdir -p /data

EXPOSE 57528

CMD ["python", "run.py"]
