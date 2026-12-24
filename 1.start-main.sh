#!/bin/bash
set -euo pipefail

# 只构建，不启动依赖库
./src/scripts/build.sh "$@"

echo -e "\n🚀 第一步：确保数据库、Redis仅常驻启动（只创建不重建）"
# 只启动一次，后续执行不会删除已有容器
docker compose up -d db redis

echo -e "\n🚀 第二步：仅重启主业务容器 alpha-chain-x"
docker compose stop alpha-chain-x
docker compose up -d alpha-chain-x

echo "✅ 主服务启动完成，查看日志：docker logs -f alpha-chain-x"