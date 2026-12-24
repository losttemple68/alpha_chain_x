# Alpha Chain X 技术文档

> 项目：数字货币量化系统
> 更新：2026-12-22
> 作者：losttemple

## 1. 项目概述

面向数字货币的量化后端，支持现货、合约网格策略，包含行情采集、指标计算、策略执行、订单管理、盈亏统计、回测引擎、管理接口。回测环境独立隔离，不影响实盘


```plaintext
策略文档: docs/网格交易策略说明文档.docx
后端路径: https://github.com/losttemple68/alpha_chain_x
前端路径: 
```


## 2. 系统边界

✅ 支持：币安现货 / 合约行情、ADX/ATR/RSI 指标、网格交易、盈亏统计、异步回测、鉴权、日志与收益查询

## 3. 技术栈

- 开发语言：Python 3.11+
- Web 框架：FastAPI
- 异步：asyncio
- 数据库：PostgreSQL
- 缓存：Redis
- ORM：SQLAlchemy
- 迁移：Alembic
- 容器：Docker + Docker Compose
- 数据校验：Pydantic
- 前端：Next.js/ React

## 4. 架构与进程

表格

| 进程 | 入口文件 | 职责 | 备注 |
| --- | --- | --- | --- |
| API 主服务 | `src/alpha_chain_x/api/main.py` | HTTP 接口、鉴权、策略配置、回测提交、订单 / 日志 / 收益查询 | 对外管理入口 |
| market_worker | `src/alpha_chain_x/workers/market_worker.py` | 行情接收、清洗、K 线推送 | 实时行情流 |
| indicator_worker | `src/alpha_chain_x/workers/indicator_worker.py` | 指标计算，结果写入缓存与数据库 | 策略、回测共用指标 |
| trade_connector_worker | `src/alpha_chain_x/workers/trade_connector_worker.py` | 交易 WebSocket、发单、接收成交回报 | 实盘交易链路 |
| sub_connector_worker | `src/alpha_chain_x/workers/sub_connector_worker.py` | 账户、行情订阅代理 | 订阅与交易链路分离 |
| backtest_worker | `src/alpha_chain_x/workers/backtest_worker.py` | 消费回测任务、运行回测、保存结果 | 独立隔离，可单独容器部署 |
| init_market 脚本 | `src/alpha_chain_x/workers/init_market.py` | 拉取交易所 K 线，计算指标并入库 | 一次性初始化任务 |

### 启动脚本说明

- `1.start-main.sh`：启动 API 主服务、交易连接器、订阅连接器，提供管理与实盘交易能力
- `2.start-collector.sh`：启动行情采集、指标计算进程；正常运行后一般无需频繁重启
- `3.start-backtest.sh`：启动回测消费进程；回测依赖预先初始化好的历史 K 线数据
- `4.init_market.sh`：执行历史数据初始化，拉取指定时间范围的 K 线、计算指标并入库

## 5. 目录架构

```plaintext
alpha_chain_x/
├── alembic/                # 数据库迁移脚本
├── nginx/                  # Nginx 反向代理配置
├── src/
│   └── alpha_chain_x/
│       ├── api/            # FastAPI 接口、鉴权、统一响应
│       ├── config/         # 全局配置
│       ├── core/           # 策略核心、指标、订单队列、抽象协议
│       ├── db/             # SQLAlchemy 会话、Redis 缓存/流/RPC
│       ├── infrastructure/# 日志、WebSocket、通知等基础设施
│       ├── models/         # 数据库表、枚举、Pydantic DTO
│       ├── repository/     # 数据访问层
│       ├── services/       # 业务服务：交易所对接、策略、回测、收益统计
│       ├── utils/          # 工具函数（精度、订单、盈亏、序列化）
│       └── workers/        # 独立后台进程：行情、指标、交易、订阅、回测、初始化
├── scripts/                # 构建、辅助脚本
├── tests/                  # 单元测试
├── *.sh                    # 服务启动脚本
├── docker-compose.yml
├── Dockerfile
├── pyproject.toml
├── uv.lock
├── .env
├── .gitignore
├── develop.md
├── LICENSE.txt
└── README.md
```

## 5. 核心流程

![策略运行流程图](assets/strategy_flow.png)

### 策略启动

API 将启动指令交给**策略引擎 StrategyEngine**，根据策略类型实例化现货 / 合约网格策略，每个策略独立协程运行；完成内部服务、Redis‑Stream 交易 & 订阅通道初始化，策略切换为运行状态。

### 行情与策略判断

行情、指标持续输入策略内核，网格策略执行交易规则，满足条件后生成下单 / 撤单任务，送入订单队列串行执行，防止并发乱序。

### 指令下发

订单请求经由 `ConnectorService`，通过 **Redis Stream 下行**发送给独立 worker：

- `sub_connector_worker`：账户、行情订阅
- `trade_connector_worker`：和币安交互，执行下单撤单

### 事件回调上报

交易所成交、账户事件经 worker 封装，通过 **Redis Stream 上行**回传给策略实例；更新订单、持仓、盈亏并记录日志。

### 策略停止

收到停止指令 → 撤销全部挂单 → 平仓持仓 → 等待持仓清空 → 释放资源，策略实例退出。

> 通信：前端与后端使用 HTTP + Redis RPC；策略与连接器依靠 Redis‑Stream 双向通信，进程之间解耦。

## 6. 数据库设计说明

使用 SQLAlchemy + Alembic 做版本迁移。

```plaintext
数据库字典: docs/db_dict.pdf
```

## 变更记录

表格

| 版本 | 日期 | 变更内容 |
| --- | --- | --- |
| v1.0 | 2026-12-22 | 初始技术文档 |
