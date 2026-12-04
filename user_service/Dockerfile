FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY migrations ./migrations
COPY gunicorn.conf.py .

RUN useradd --create-home appuser
USER appuser

EXPOSE 8081 50051

CMD ["sh", "-c", "flask --app app.views db upgrade && exec gunicorn -c gunicorn.conf.py app.views:app"]
