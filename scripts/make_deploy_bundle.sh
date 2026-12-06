#!/usr/bin/env bash
# 打一个可直接上传到腾讯云 CloudBase 云托管的代码包（含 Dockerfile）
set -euo pipefail

cd "$(dirname "$0")/.."
OUT="dist"
ZIP="$OUT/crm-cloudbase.zip"

mkdir -p "$OUT"
rm -f "$ZIP"

zip -r "$ZIP" \
  app.py run.sh requirements.txt Dockerfile .dockerignore \
  server static \
  -x "*/__pycache__/*" "*.pyc" "*.db" "*.db-wal" "*.db-shm" >/dev/null

echo "已生成 $ZIP ($(du -h "$ZIP" | cut -f1))"
echo "上传后在云托管里选择「Dockerfile 构建」，端口填 8080。"
