backup_logs() {
  local SCRIPT_DIR="$1"
  local PROJECT_ROOT="$2"

  # 日志根目录
  local LOGS_DIR="/app/logs"
  local BACKUP_DIR="$LOGS_DIR/backup"
  local START_TIME=$(date '+%Y%m%d_%H%M%S')
  local run_mode="${RUN_MODE:-unknown}"

  # 文件锁：避免api和collector同时执行备份争抢文件
  exec 9>/var/lock/log_backup.lock
  if ! flock -n 9; then
    echo "⚠️ [$run_mode] 备份任务正在运行，本次跳过"
    return 1
  fi

  # 自动创建全部必须目录
  mkdir -p \
    "$BACKUP_DIR/app" \
    "$BACKUP_DIR/collector" \
    "$BACKUP_DIR/backtest" \
    "$LOGS_DIR/strategy_log" \
    "$LOGS_DIR/backtest_log" \
    "$LOGS_DIR/market" \
    "$LOGS_DIR/factor" \
    "$LOGS_DIR/collector"

  if [ "$run_mode" = "api" ]; then
    echo "📦【API模式】开始备份归属日志"
    local CURRENT_BACKUP="$BACKUP_DIR/app/backup_$START_TIME"
    mkdir -p "$CURRENT_BACKUP"

    # 根目录下直接 *.log（api主日志）剪切归档
    find "$LOGS_DIR" -maxdepth 1 -type f -name "*.log" | while read -r f; do
      mv "$f" "$CURRENT_BACKUP/"
    done

    # API专属：策略日志
    local STRATEGY_LOG_DIR="$LOGS_DIR/strategy_log"
    find "$STRATEGY_LOG_DIR" -maxdepth 1 -type f -name "*.log" | while read -r f; do
      mv "$f" "$CURRENT_BACKUP/"
    done

    echo "✅【API】备份完成：$CURRENT_BACKUP"

  elif [ "$run_mode" = "collector" ]; then
    echo "📦【采集器模式】开始备份归属日志"
    local CURRENT_BACKUP="$BACKUP_DIR/collector/backup_$START_TIME"
    mkdir -p "$CURRENT_BACKUP"

    # Collector专属：market、factor、collector目录日志
    local MARKET_LOG_DIR="$LOGS_DIR/market"
    find "$MARKET_LOG_DIR" -maxdepth 1 -type f -name "*.log" | while read -r f; do
      mv "$f" "$CURRENT_BACKUP/"
    done

    local FACTOR_LOG_DIR="$LOGS_DIR/factor"
    find "$FACTOR_LOG_DIR" -maxdepth 1 -type f -name "*.log" | while read -r f; do
      mv "$f" "$CURRENT_BACKUP/"
    done

    local COLLECTOR_LOG_DIR="$LOGS_DIR/collector"
    find "$COLLECTOR_LOG_DIR" -maxdepth 1 -type f -name "*.log" | while read -r f; do
      mv "$f" "$CURRENT_BACKUP/"
    done

    echo "✅【Collector】备份完成：$CURRENT_BACKUP"

  elif [ "$run_mode" = "backtest" ]; then
    echo "📦【回测模式】开始备份归属日志"
    local CURRENT_BACKUP="$BACKUP_DIR/backtest/backup_$START_TIME"
    mkdir -p "$CURRENT_BACKUP"

    # Backtest专属：回测日志
    local BACKTEST_LOG_DIR="$LOGS_DIR/backtest_log"
    find "$BACKTEST_LOG_DIR" -maxdepth 1 -type f -name "*.log" | while read -r f; do
      mv "$f" "$CURRENT_BACKUP/"
    done

    echo "✅【Backtest】备份完成：$CURRENT_BACKUP"

  else
    echo "⚠️ 未知RUN_MODE：$run_mode，不执行日志剪切备份"
  fi

  # 释放文件锁
  flock -u 9
}
