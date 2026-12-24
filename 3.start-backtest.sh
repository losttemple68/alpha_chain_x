#!/bin/bash
set -euo pipefail

export BUILD_SERVICE="alpha-chain-x-backtest"
COMPOSE_FILE="docker-compose.yml"

# ============ 只透传 --clean / -c 给 build.sh ============
BUILD_ARGS=()
for arg in "$@"; do
  case "$arg" in
    --clean|-c)
      BUILD_ARGS+=("$arg")
      ;;
    *)
      echo "启动脚本不支持参数：$arg"
      echo "用法: $0 [--clean|-c]"
      exit 1
      ;;
  esac
done

# ============ 校验 ============
if [[ -z "${BUILD_SERVICE}" ]]; then
  echo "错误：BUILD_SERVICE 为空"
  exit 1
fi
if [[ "${BUILD_SERVICE}" == -* ]]; then
  echo "错误：BUILD_SERVICE 不能以 '-' 开头：${BUILD_SERVICE}"
  exit 1
fi
if [[ ! -f "${COMPOSE_FILE}" ]]; then
  echo "错误：未找到 Compose 文件 ${COMPOSE_FILE}"
  exit 1
fi
if [[ ! -x "./src/scripts/build.sh" ]]; then
  echo "错误：./src/scripts/build.sh 不存在或不可执行"
  exit 1
fi

# ============ 构建 ============
./src/scripts/build.sh "${BUILD_ARGS[@]}"

# ============ 拉起依赖 ============
echo -e "\n🚀 拉起依赖 db、redis"
docker compose -f "${COMPOSE_FILE}" up -d db redis

# ============ 常驻启动（服务名硬编码，避免变量污染） ============
echo -e "\n🚀 常驻启动 alpha-chain-x-backtest（容器内 RUN_MODE=collector 控制后台任务）"
docker compose -f "${COMPOSE_FILE}" up -d alpha-chain-x-backtest

echo -e "\n✅ 启动完成"
echo "日志查看：docker compose -f ${COMPOSE_FILE} logs -f alpha-chain-x-backtest"