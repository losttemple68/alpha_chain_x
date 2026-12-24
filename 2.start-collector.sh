#!/bin/bash
set -euo pipefail

./src/scripts/build.sh "$@"

echo -e "\n📈 第一步：保证db、Redis已运行，不做重建操作"
docker compose up -d db redis

echo -e "\n📈 第二步：只启动行情采集器，不触碰主API容器"
docker compose up -d alpha-chain-x-collector

echo "✅ 采集器启动完成，查看日志：docker logs -f alpha-chain-x-collector"