# 国际物流CRM —— 腾讯云 CloudBase 云托管镜像
# 单实例 + 持久卷：SQLite 只能单写，云托管必须把 minNum/maxNum 都设为 1，
# 并把 /data 挂到持久存储（CFS / 文件存储），否则每次发布都会丢数据。
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CRM_HOST=0.0.0.0 \
    CRM_PORT=8080 \
    CRM_DATA_DIR=/data \
    CRM_DB_PATH=/data/crm.db \
    CRM_SEED_DEMO=0 \
    CRM_SECURE_COOKIE=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# 容器内没挂载持久卷时也能跑（数据会随实例重启丢失，仅用于试跑）
RUN mkdir -p /data && useradd -m -u 10001 crm && chown -R crm:crm /data /app
USER crm

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=15s --retries=3 \
    CMD python3 -c "import urllib.request;raise SystemExit(0 if urllib.request.urlopen('http://127.0.0.1:8080/api/health',timeout=2).status==200 else 1)"

CMD ["python3", "app.py"]
