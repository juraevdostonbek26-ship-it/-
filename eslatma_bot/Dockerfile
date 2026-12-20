# DOJU Эслатма Котиби — сервер образи (Python + Postgres уловчиси)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8000
WORKDIR /app
COPY eslatma_bot/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY eslatma_bot/ .
RUN useradd -r -s /usr/sbin/nologin doju && chown -R doju /app
USER doju
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/healthz',timeout=4)"
CMD ["python", "server.py"]
