#!/bin/bash
set -euo pipefail

# 安全加载 .env，过滤注释、空行、引号
load_env() {
  if [ -f .env ]; then
    while IFS='=' read -r key value || [ -n "$key" ]; do
      key=$(echo "$key" | xargs)
      [[ -z "$key" || "$key" =~ ^# ]] && continue

      value=$(echo "$value" | sed 's/#.*$//' | xargs)
      value=$(echo "$value" | sed "s/^['\"]//;s/['\"]$//")

      export "$key"="$value"
    done < .env
  fi

  # 默认值
  export PORT=${PORT:-5545}
  export HOST=${HOST:-0.0.0.0}
  export WORKERS=${WORKERS:-4}
}

# 打印配置
print_env() {
  echo "====================================="
  echo "PORT:                $PORT"
  echo "HOST:                $HOST"
  echo "WORKERS:             $WORKERS"
  echo "====================================="
}