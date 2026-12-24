# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.



class RedisKeyPatterns:
    """Redis 键模式常量（包含占位符模板）"""
    CAPTCHA_KEY = "captcha:{captcha_type}:{email}"
    QUOTE_DATA = "quote:{exchange}:{product_type}:{symbol}"
    KLINE_DATA = "kline:{exchange}:{product_type}:{symbol}:{interval}"
    INDICATOR_DATA = "indicator:{exchange}:{symbol}"

    STRATEGY_LOCK = "strategy:lock:{strategy_id}"

    STRATEGY_GRID  = {
        "GRID_CENTER_PRICE": "strategy:grid:center_price:{strategy_id}",
        "LAST_REBUILD_TS": "strategy:grid:last_rebuild_ts:{strategy_id}",
        "BAD_POS_ADJUST_TASKS": "strategy:grid:bad_pos_adjust_tasks:{strategy_id}",
        "REFILL_REPOST_TASKS": "strategy:grid:refill_repost_tasks:{strategy_id}",
    }

    MARKET_DATA = {
        "FRE_RATE": "market:free_rate:{exchange}:{product_type}:{symbol}",
        "FUNDING_RATE_ALL": "market:funding_rate_all:{exchange}",
    }

    GLOBAL_CHANNEL = {
        "REQUEST": "global:channel:request",   # 所有服务通用
        "REPLY": "global:channel:reply"        # 所有回复通用
    }

    CONNECTOR_SUB_CHANNEL = {
        # 下行：主进程 → SubWorker 下发订阅命令
        "CONNECTOR_DOWN_REQ": "sub:connector:down:req",
        "CONNECTOR_DOWN_REPLY": "sub:connector:down:reply",
        # 上行：SubWorker → 主进程上报账户事件
        "CONNECTOR_UP_REQ": "sub:connector:up:req",
        "CONNECTOR_UP_REPLY": "sub:connector:up:reply",
    }

    CONNECTOR_TRADE_CHANNEL = {
        # 下行：主进程 → TradeWorker 下发交易命令
        "CONNECTOR_DOWN_REQ": "trade:connector:down:req",
        "CONNECTOR_DOWN_REPLY": "trade:connector:down:reply",
        # 上行：TradeWorker → 主进程上报交易事件
        "CONNECTOR_UP_REQ": "trade:connector:up:req",
        "CONNECTOR_UP_REPLY": "trade:connector:up:reply",
    }

    # 1. 任务队列（保证顺序、不丢失、阻塞执行）
    BACKTEST_QUEUE = "queue:backtest"

    # 2. 持久化存储（任务信息/状态/进度/结果）
    BACKTEST = {
        "TASK": "backtest:task:{task_id}",          # 任务完整数据
        "STATUS": "backtest:status:{task_id}",      # 状态 PENDING/RUNNING/SUCCESS/FAILED
        "PROGRESS": "backtest:progress:{task_id}",  # 0~100
        "RESULT": "backtest:result:{task_id}",      # 回测结果
        "CHANNEL": "backtest:channel:{task_id}"     # 进度/结果发布频道
    }

