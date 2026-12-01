# Build from the repository root:
#   docker build -f app-compliance/Dockerfile -t compliance-demo .
#   docker run --rm -p 8000:8000 compliance-demo
FROM python:3.12-slim
WORKDIR /srv
COPY pyproject.toml README.md ./
COPY core core
COPY plugins plugins
COPY app-compliance app-compliance
RUN pip install --no-cache-dir . "fastapi>=0.110" "uvicorn>=0.29"
ENV PYTHONPATH=/srv:/srv/app-compliance \
    DEMO_MODE=1 BIND=0.0.0.0 PORT=8000 \
    AUDIT_PATH=/tmp/audit.jsonl COMPLIANCE_DATA_DIR=/tmp/data
EXPOSE 8000
USER nobody
CMD ["python", "-m", "compliance_app"]
