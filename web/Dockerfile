FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8080

WORKDIR /app

COPY requirements.txt /app/web/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/web/requirements.txt \
    && groupadd --system app \
    && useradd --system --gid app --no-create-home app

COPY __init__.py app.py auth.py /app/web/
COPY templates/ /app/web/templates/
COPY static/ /app/web/static/

USER app
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, urllib.request; response = urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/health', timeout=3); assert response.status == 200"

CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT} --workers 2 --threads 4 --timeout 30 --error-logfile - 'web.app:create_app()'"]
