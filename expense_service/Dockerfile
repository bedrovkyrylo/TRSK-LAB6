FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY migrations ./migrations

RUN useradd --create-home appuser
USER appuser

EXPOSE 8080

CMD ["sh", "-c", "flask --app app.views db upgrade && exec gunicorn --bind 0.0.0.0:8080 app.views:app"]
