FROM python:3.11-alpine

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv/lab-orchestrator

RUN apk add --no-cache docker-cli

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app.py .

EXPOSE 7000

CMD ["python", "app.py"]

