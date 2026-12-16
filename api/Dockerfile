FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt /app/api/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/api/requirements.txt \
    && groupadd --system app \
    && useradd --system --gid app --no-create-home app

COPY . /app/api/
USER app
EXPOSE 5002

HEALTHCHECK --interval=5s --timeout=4s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5002/api/health', timeout=3)"

CMD ["gunicorn", "--bind", "0.0.0.0:5002", "api.app:create_app()"]
