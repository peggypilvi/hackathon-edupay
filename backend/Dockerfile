FROM python:3.12-slim
WORKDIR /workspace/backend
COPY backend/ ./
RUN pip install --no-cache-dir '.[test]'
COPY fixtures/demo.json /workspace/fixtures/demo.json
COPY fixtures/documents/ /workspace/fixtures/documents/
COPY contracts/*.json /workspace/contracts/
COPY docs/API.md /workspace/docs/API.md
COPY tests/ /workspace/tests/
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
