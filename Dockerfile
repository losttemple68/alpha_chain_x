# ========== 基础公共层 ==========
FROM python:3.12-slim-bookworm AS base

ENV UV_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
ENV PYTHONUNBUFFERED=1
ENV VIRTUAL_ENV=/app/.venv
ENV PATH="${VIRTUAL_ENV}/bin:$PATH"

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

RUN pip install uv==0.9.26
RUN uv --version

# 启用 uv 字节码编译优化，提升启动性能
# 参考：https://docs.astral.sh/uv/guides/integration/docker/#compiling-bytecode
ENV UV_COMPILE_BYTECODE=1

# 设置 uv 的链接模式为 copy（复制依赖文件而非链接）
# 参考：https://docs.astral.sh/uv/guides/integration/docker/#caching
ENV UV_LINK_MODE=copy

# 设置工作目录为 /app
WORKDIR /app/

# 将虚拟环境的 bin 目录添加到 PATH 的最前面
# 确保容器优先使用虚拟环境中的可执行文件
# 参考：https://docs.astral.sh/uv/guides/integration/docker/#using-the-environment
ENV PATH="/app/.venv/bin:$PATH"

# 第一步依赖安装：使用缓存优化构建速度
# 此步骤仅安装项目声明的主要依赖（基于 uv.lock 和 pyproject.toml），不安装 workspace 依赖
# 参考：https://docs.astral.sh/uv/guides/integration/docker/#intermediate-layers
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-workspace --package alpha-chain-x

# 复制项目配置文件到容器
COPY ./pyproject.toml ./uv.lock ./.env /app/ 

# 复制应用源码到容器
COPY ./src/alpha_chain_x /app/src/alpha_chain_x

# 创建启动脚本
COPY ./src/scripts/ /app/src/scripts/
RUN chmod +x /app/src/scripts/*.sh

# 第二步：完全同步项目依赖
# 这一步在源码已复制后执行，确保所有依赖（包括可能需要的开发依赖）安装完成
# 同样使用缓存加速
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --package alpha-chain-x

# 切换工作目录,logs同级目录
WORKDIR /app

# 容器启动命令：使用 FastAPI 的 fastapi 命令运行应用
# 启动 4 个 worker 进程，指定应用入口为 app/main.py
CMD ["/app/src/scripts/start.sh"]