#!/bin/bash
set -euo pipefail

# 加载项目内部公共脚本
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "${SCRIPT_DIR}/env.sh"
source "${SCRIPT_DIR}/log_backup.sh"

# 加载环境变量并打印
load_env
print_env

# 项目根目录
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
APP_MODULE="alpha_chain_x.workers.main:app"

# 日志备份、数据库初始化（两个模式都执行）
backup_logs "$SCRIPT_DIR" "$PROJECT_ROOT"

# ====================== 按运行模式分流 ======================
if [[ "${RUN_MODE:-api}" == "api" ]]; then
    # 订阅Worker
    if [[ "${SUB_WORKER:-false}" == "true" ]]; then
        echo "✅ 启动订阅 sub_worker"
        python src/alpha_chain_x/workers/sub_connector_worker.py &
    fi

    # 交易Worker
    if [[ "${TRADE_WORKER:-false}" == "true" ]]; then
        echo "✅ 启动交易 trade_worker"
        python src/alpha_chain_x/workers/trade_connector_worker.py &
    fi

    echo "====================================="
    echo "运行模式：API 主服务容器"
    echo "仅启动 Uvicorn 接口服务，不启动后台Worker"
    echo "====================================="
    exec uvicorn --host "$HOST" --port "$PORT" --workers "$WORKERS" "$APP_MODULE"

elif [[ "${RUN_MODE}" == "collector" ]]; then
    echo "====================================="
    echo "运行模式：后台任务Worker容器（行情/回测/因子）"
    echo "====================================="

    # 行情订阅Worker
    if [[ "${MARKET_WORKER:-false}" == "true" ]]; then
        echo "✅ 启动行情订阅 worker"
        python src/alpha_chain_x/workers/market_worker.py &
    fi

    # 因子计算Worker
    if [[ "${INDICATOR_WORKER:-false}" == "true" ]]; then
        echo "✅ 启动因子计算 worker"
        python src/alpha_chain_x/workers/indicator_worker.py &
    fi

    echo "所有后台Worker已后台驻留，容器保持运行..."
    wait

elif [[ "${RUN_MODE}" == "backtest" ]]; then
    echo "====================================="
    echo "运行模式：回测 backtest_worker"
    echo "====================================="

    echo "✅ 启动回测 worker"
    python src/alpha_chain_x/workers/backtest_worker.py &

    echo "backtest worker 已启动，容器保持运行..."
    wait

else
    echo "错误：未知 RUN_MODE=${RUN_MODE}，仅支持 api / collector / backtest"
    exit 1
fi
