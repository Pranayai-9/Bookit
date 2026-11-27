FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml .
RUN pip install --no-cache-dir pydantic cryptography pyyaml numpy google-genai fastapi uvicorn sqlalchemy alembic httpx pyjwt
COPY . .
CMD ["uvicorn", "services.gateway.main:app", "--host", "0.0.0.0", "--port", "8000"]
