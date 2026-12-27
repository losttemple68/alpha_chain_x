# Alpha Chain X

数字货币量化交易系统，支持币安现货、合约网格策略，集成行情采集、指标计算、策略引擎、订单管理、盈亏统计与独立隔离回测。

> 作者：losttemple  
> 更新日期：2026-12-24  
> 后端：https://github.com/losttemple68/alpha_chain_x  
> 后端gitcode: https://gitcode.com/lstpl/alpha_chain_x  
> 环境搭建: [develop.md](./develop.md)   
> 策略文档: [网格交易策略说明文档.pdf](./docs/网格交易策略说明文档.pdf)  
> 前端：https://github.com/losttemple68/alpha-web  
> 前端gitcode: https://gitcode.com/lstpl/alpha-web  
> 项目介绍: https://youtu.be/P-Sq1-2jiT4  
> B站: [bilibili.com/video/BV1ow2Ez2Eht/](https://www.bilibili.com/video/BV1ow2Ez2Eht/?vd_source=cd550347a64cbbe134ca56af6497d22c)

## ✨ 功能清单
- 币安现货、合约实时行情接入
- ADX / ATR / RSI 指标计算
- 网格交易策略引擎，支持现货、合约差异化规则
- 订单生命周期管理，FIFO 盈亏统计
- 独立隔离回测引擎，不影响实盘
- 策略启停、日志、收益查询管理接口
- 交易、订阅 worker 解耦，异步通信

## 🛠 技术栈
- Python 3.11+ | FastAPI | asyncio
- PostgreSQL | Redis
- SQLAlchemy + Alembic
- Docker + Docker Compose
- Pydantic
- Next.js + React（前端）

## 📐 系统架构
```mermaid
flowchart LR
    Frontend["Next.js / React 前端"] -->|HTTPS| API["API 主服务<br/>FastAPI"]

    API <-->|Redis| StrategyEngine["StrategyEngine<br/>实盘策略引擎"]

    subgraph "数据采集与指标"
        MW["market_worker<br/>行情采集清洗"] --> IW["indicator_worker<br/>ADX/ATR/RSI 指标计算"]
        IW --> Redis["Redis<br/>RPC + Stream + 缓存"]
    end

    subgraph "实盘交易链路"
        StrategyEngine -->|Redis Stream 下行| CS["ConnectorService"]
        CS --> TC["trade_connector_worker<br/>币安下单、成交回报"]
        CS --> SC["sub_connector_worker<br/>账户、行情订阅代理"]
        TC -->|Redis Stream 上行| StrategyEngine
        SC -->|Redis Stream 上行| StrategyEngine
    end

    subgraph "数据存储"
        PG["PostgreSQL<br/>策略、订单、盈亏、日志"]
        Redis
    end

    subgraph "回测进程（独立隔离）"
        BTW["backtest_worker<br/>独立回测进程"]
    end

    API -->|Redis RPC 提交回测任务| BTW
    BTW --> PG
    BTW --> Redis

    MW --> Redis
    StrategyEngine --> Redis
    StrategyEngine --> PG
```

## 🖼️ Web 前端面板
> 基于 Next.js + React 实现可视化管理面板，支持策略配置、盈亏监控、回测结果查看、订单快照详情展示

<img src="docs/assets/strategy_detail_04.png" width="800" alt="策略详情">

<img src="docs/assets/backtest_02.png" width="800" alt="回测结果">