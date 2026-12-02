# Build from orchestrator/: docker build -t agentverse-orchestrator .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Generated gRPC stubs (app/grpc_gen) are part of the package, not regenerated at build time.
COPY app ./app

ENV ORCH_DB=/data/orchestrator.db
VOLUME ["/data"]
EXPOSE 8002

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002"]
