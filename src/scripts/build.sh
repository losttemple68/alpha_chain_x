#!/bin/bash
set -euo pipefail

# ============ 参数解析：只接受 --clean / -c ============
NO_CACHE=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --clean|-c)
      NO_CACHE=1
      shift
      ;;
    *)
      echo "未知参数：$1"
      echo "用法: $0 [--clean|-c]"
      exit 1
      ;;
  esac
done

COMPOSE_FILE="docker-compose.yml"
ENV_FILE=".env"

# ============ 基础校验 ============
if [[ ! -f "${COMPOSE_FILE}" ]]; then
  echo "错误：未找到 Compose 文件 ${COMPOSE_FILE}"
  exit 1
fi

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "错误：未找到环境配置文件 ${ENV_FILE}"
  exit 1
fi

# ============ 加载 .env（跳过注释和空行） ============
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" =~ ^# ]] && continue
  [[ -z "${line//[[:space:]]/}" ]] && continue
  export "$line"
done < "${ENV_FILE}"

echo "====================================="
echo "目标构建环境: default(主环境)"
echo "Compose 文件: ${COMPOSE_FILE}"
echo "Env 文件:     ${ENV_FILE}"
if [[ -n "${BUILD_SERVICE:-}" ]]; then
  echo "限定构建服务: ${BUILD_SERVICE}"
else
  echo "限定构建服务: 全部服务"
fi
echo "====================================="

# ============ build 选项数组 ============
BUILD_ARGS=()

if [[ ${NO_CACHE} -eq 1 ]]; then
  echo "✅ 构建模式：无缓存全新构建"
  BUILD_ARGS+=(--no-cache)
else
  echo "✅ 构建模式：复用缓存增量构建"
fi
echo "====================================="

# ============ 服务名校验与追加（关键修复点） ============
SERVICE_ARGS=()
if [[ -n "${BUILD_SERVICE:-}" ]]; then
  if [[ "${BUILD_SERVICE}" == -* ]]; then
    echo "错误：BUILD_SERVICE 不能以 '-' 开头：${BUILD_SERVICE}"
    exit 1
  fi
  SERVICE_ARGS+=("${BUILD_SERVICE}")
fi

# 服务名放在所有选项之后
DOCKER_BUILDKIT=1 docker compose -f "${COMPOSE_FILE}" build "${BUILD_ARGS[@]}" "${SERVICE_ARGS[@]}"

echo -e "\n🎉 镜像构建完成"