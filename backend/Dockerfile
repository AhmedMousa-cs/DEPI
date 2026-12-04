
# syntax=docker/dockerfile:1

FROM python:3.11-slim

WORKDIR /code

COPY requirements.txt constraints.txt .

RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install \
    --default-timeout=300 \
    --retries=10 \
    -r requirements.txt -c constraints.txt

COPY . .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
