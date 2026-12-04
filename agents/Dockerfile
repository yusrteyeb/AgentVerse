# One image for the four agents; AGENT_NAME selects the entrypoint (financial|technical|market|risk).
# Build from agents/: docker build -t agentverse-agents .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Generated gRPC stubs are part of the package (not regenerated at build time).
COPY agentverse_agents ./agentverse_agents

ENV AGENT_NAME=financial \
    LLM_PROVIDER=mock

CMD ["sh", "-c", "python -m agentverse_agents.${AGENT_NAME}"]
