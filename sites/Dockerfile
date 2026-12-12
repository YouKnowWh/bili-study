FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=secret,id=ca,target=/etc/ssl/certs/ca-certificates.crt PIP_CERT=/etc/ssl/certs/ca-certificates.crt pip install --no-cache-dir -r requirements.txt
COPY --chmod=644 plugin/*.py ./
ENV PYTHONDONTWRITEBYTECODE=1 BILI_STUDY_DATA=/tmp/bili
ENTRYPOINT ["python", "-u", "site_client.py", "--config", "/config/client.json"]
