# Build from the repository root:
#   docker build -f app-support/Dockerfile -t support-demo .
#   docker run --rm -p 8001:8001 support-demo
FROM python:3.12-slim
WORKDIR /srv
COPY pyproject.toml README.md ./
COPY core core
COPY plugins plugins
COPY app-support app-support
RUN pip install --no-cache-dir . "fastapi>=0.110" "uvicorn>=0.29" "pydantic>=2"
ENV PYTHONPATH=/srv:/srv/app-support \
    DEMO_MODE=1 BIND=0.0.0.0 PORT=8001 \
    AUDIT_PATH=/tmp/audit.jsonl SUPPORT_DATA_DIR=/tmp/data
EXPOSE 8001
USER nobody
CMD ["python", "-m", "support_app"]
