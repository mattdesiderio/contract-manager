#!/bin/sh
# Démarrage du conteneur : migrations, compte administrateur, puis serveur.
set -e
python manage.py migrate --noinput
if [ -n "$CM_ADMIN_USERNAME" ] && [ -n "$CM_ADMIN_PASSWORD" ]; then
  python manage.py creer_admin
fi
if [ "$CM_DONNEES_DEMO" = "1" ]; then
  python manage.py donnees_demo || true
fi
exec gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers "${GUNICORN_WORKERS:-3}" --access-logfile -
