FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[api]" && useradd -m greengpu && mkdir /data && chown greengpu /data

USER greengpu
ENV GREENGPU_DB=/data/greengpu.db
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "greengpu.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
