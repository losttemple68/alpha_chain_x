# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import time
from functools import wraps
from alpha_chain_x.infrastructure.logging.logger_factory import logger


class ExecutionTimer:
    """函数执行耗时装饰器，支持自定义Logger、毫秒级监控"""
    def __init__(self, warn_threshold_ms: float = 1000.0, logger = logger):
        self.warn_threshold_ms = warn_threshold_ms
        self.logger = logger # 未传使用默认logger

    def time(self, func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            start = time.perf_counter()
            result = func(*args, **kwargs)
            cost_ms = (time.perf_counter() - start) * 1000

            if cost_ms > self.warn_threshold_ms:
                self.logger.warning(
                    f"Func [{func.__name__}] slow, cost: {cost_ms:.2f} ms | threshold: {self.warn_threshold_ms} ms"
                )
            return result
        return wrapper


# 全局默认实例（使用默认logger，阈值1000ms）
EXECUTION_TIMER = ExecutionTimer(warn_threshold_ms=1000.0)