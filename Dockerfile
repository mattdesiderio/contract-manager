FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_MEDIA_ROOT=/data/media

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN DJANGO_SECRET_KEY=construction python manage.py collectstatic --noinput \
    && useradd --create-home appli && mkdir -p /data/media && chown -R appli /data /app
USER appli

EXPOSE 8000
CMD ["sh", "docker/demarrage.sh"]
