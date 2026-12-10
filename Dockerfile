# Railway builds from the repository root so the API image can include the SPA.
FROM python:3.11-slim

WORKDIR /code

COPY backend/requirements.txt ./requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install --default-timeout=300 --retries=10 -r requirements.txt

COPY backend ./backend
COPY frontend ./backend/frontend
WORKDIR /code/backend

CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
