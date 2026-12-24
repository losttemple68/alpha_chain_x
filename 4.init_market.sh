#!/bin/bash
set -euo pipefail

# ========== 在这里改你的配置 ==========
SYMBOL="BTCUSDT"
DO_CLEAR="false"
# 拉取历史k线，存入数据库中
DO_MARKET="true"
# 合成因子数据，存入数据库中
DO_INDICATOR="true"
# 2026-10-1 0:0:0
START_TS="1790784000000"
# 2026-11-1 0:0:0
END_TS="1793462400000"
# ======================================

APP_ROOT="/app"
APP_SRC="/app/src"

init_database() {
  echo "====================================="
  echo "=== 行情&因子初始化 ==="
  echo "SYMBOL:        $SYMBOL"
  echo "CLEAR:         $DO_CLEAR"
  echo "MARKET:        $DO_MARKET"
  echo "INDICATOR:     $DO_INDICATOR"
  echo "START_TS:      $START_TS"
  echo "END_TS:        $END_TS"
  echo "====================================="

  # 用数组拼参数，避免空格/引号问题
  local ARGS=()
  if [[ "$DO_CLEAR" == "true" ]]; then
    ARGS+=(--clear)
  fi
  if [[ "$DO_MARKET" == "true" ]]; then
    ARGS+=(--market)
  fi
  if [[ "$DO_INDICATOR" == "true" ]]; then
    ARGS+=(--indicator)
    ARGS+=(--start-ts "$START_TS" --end-ts "$END_TS")
  fi

  if [[ ${#ARGS[@]} -eq 0 ]]; then
    echo "✅ 没有指定任务，退出"
    return 0
  fi

  echo -e "\n🔨 重新构建 backtest 镜像"
  docker compose build --no-cache alpha-chain-x-backtest

  echo -e "\n🚀 拉起 db、redis"
  docker compose up -d db redis

  echo -e "\n🚀 容器内执行初始化脚本"
  docker compose run --rm \
    -e PYTHONPATH="${APP_SRC}:${APP_ROOT}" \
    alpha-chain-x-backtest \
    python src/alpha_chain_x/workers/init_market.py "${ARGS[@]}" --symbol "$SYMBOL"
}

init_database
