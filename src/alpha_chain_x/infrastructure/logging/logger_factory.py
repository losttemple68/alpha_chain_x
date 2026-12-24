# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from .uvic_logger import UvicLogger
from alpha_chain_x.config.settings import settings
import threading
from typing import Optional, Dict, Any

_lock = threading.Lock()
_instances: dict[str, UvicLogger] = {}
_initialized: dict[str, bool] = {}


def _get_logger_instance(key: str, name: str, log_file: str, level: int = settings.LOG_LEVEL) -> UvicLogger:
    """线程安全懒加载日志器工厂，只实例化，不启动异步消费任务"""
    if _initialized.get(key, False):
        return _instances[key]

    with _lock:
        if not _initialized.get(key, False):
            inst = UvicLogger(
                name=name,
                level=level,
                log_file=log_file
            )
            _instances[key] = inst
            _initialized[key] = True

    return _instances[key]


# -------------------------- 主日志代理 --------------------------
class AppLoggerProxy:
    @property
    def _inst(self) -> UvicLogger:
        import os
        run_mode = os.getenv("RUN_MODE", "api")
        if run_mode == "collector":
            log_path = 'logs/collector/{date}.log'
        else:
            log_path = 'logs/{date}.log'

        return _get_logger_instance(
            key="main",
            name=settings.PROJECT_NAME,
            log_file=log_path
        )

    def debug(self, m):
        self._inst.debug(m)

    def info(self, m):
        self._inst.info(m)

    def warning(self, m):
        self._inst.warning(m)

    def error(self, m):
        self._inst.error(m)

    def critical(self, m):
        self._inst.critical(m)

    def exception(self, m):
        self._inst.exception(m)

    def print_full_stack(self):
        self._inst.print_full_stack()

    async def start(self):
        await self._inst.start()

    async def close(self):
        if "main" in _instances:
            await _instances["main"].close()
            del _instances["main"]
            _initialized["main"] = False


# -------------------------- 因子日志代理 --------------------------
class FactorLoggerProxy(AppLoggerProxy):
    @property
    def _inst(self) -> UvicLogger:
        return _get_logger_instance(
            key="factor",
            name=f"{settings.PROJECT_NAME}_FactorResult",
            log_file='logs/factor/{date}_factor_value.log'
        )

    def record_factor(self, symbol: str, dt: str, factor: str, val: float):
        self.info(f"SYMBOL={symbol},TIME={dt},FACTOR={factor},VAL={val:.6f}")

    def record_batch(self, symbol: str, dt: str, data: Dict[str, float]):
        kv = ",".join(f"{k}:{v:.6f}" for k, v in data.items())
        self.info(f"BATCH|SYMBOL={symbol},TIME={dt},{kv}")

    async def start(self):
        await self._inst.start()

    async def close(self):
        if "factor" in _instances:
            await _instances["factor"].close()
            del _instances["factor"]
            _initialized["factor"] = False


# -------------------------- 行情日志代理 --------------------------
class MarketLoggerProxy(AppLoggerProxy):
    @property
    def _inst(self) -> UvicLogger:
        return _get_logger_instance(
            key="market",
            name=f"{settings.PROJECT_NAME}_MarketData",
            log_file='logs/market/{date}_market_data.log'
        )

    def record_funding_rate(self, symbol: str, mark_price: float, rate: float, next_time: int):
        msg = f"FUNDING|SYMBOL={symbol},MARK_PRICE={mark_price:.2f},RATE={rate:.6f},NEXT_TIME={next_time}"
        self.info(msg)

    def record_kline_fetch(self, symbol: str, interval: str, start_ts: int, end_ts: int, count: int):
        msg = f"KLN_FETCH|SYMBOL={symbol},INTERVAL={interval},START={start_ts},END={end_ts},BAR_COUNT={count}"
        self.info(msg)

    def record_ws_tick(self, symbol: str, price: float, timestamp: int):
        msg = f"WS_TICK|SYMBOL={symbol},PRICE={price:.2f},TS={timestamp}"
        self.info(msg)

    async def start(self):
        await self._inst.start()

    async def close(self):
        if "market" in _instances:
            await _instances["market"].close()
            del _instances["market"]
            _initialized["market"] = False


# -------------------------- 回测日志代理 --------------------------
class BacktestLoggerProxy(AppLoggerProxy):
    @property
    def _inst(self) -> UvicLogger:
        return _get_logger_instance(
            key="backtest",
            name=f"{settings.PROJECT_NAME}_Backtest",
            log_file='logs/backtest_log/{date}_backtest.log'
        )

    def record_task_start(self, task_id: str, symbol: str, interval: str):
        msg = f"BT_START|TASK_ID={task_id},SYMBOL={symbol},INTERVAL={interval}"
        self.info(msg)

    def record_task_finish(self, task_id: str, pnl: float, total_bar: int):
        msg = f"BT_FINISH|TASK_ID={task_id},PNL={pnl:.4f},BAR_COUNT={total_bar}"
        self.info(msg)

    def record_task_error(self, task_id: str, err_msg: str):
        msg = f"BT_ERROR|TASK_ID={task_id},ERR={err_msg}"
        self.error(msg)

    async def start(self):
        await self._inst.start()

    async def close(self):
        if "backtest" in _instances:
            await _instances["backtest"].close()
            del _instances["backtest"]
            _initialized["backtest"] = False


# 全局导出实例
logger = AppLoggerProxy()
factor_logger = FactorLoggerProxy()
market_logger = MarketLoggerProxy()
bt_logger = BacktestLoggerProxy()

# 统一批量启动所有日志异步消费任务（必须在lifespan调用）
async def start_all_loggers():
    await logger.start()
    await factor_logger.start()
    await market_logger.start()
    await bt_logger.start()

# 统一批量关闭所有日志
async def close_all_logger():
    await logger.close()
    await factor_logger.close()
    await market_logger.close()
    await bt_logger.close()
