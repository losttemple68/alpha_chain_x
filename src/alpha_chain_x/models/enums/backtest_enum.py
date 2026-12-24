# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from enum import StrEnum

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.exchange_enum import PositionMode, ProductType

class KlineInterval(StrEnum):
    M1 = "1m"
    H1 = "1h"
    H4 = "4h"
    D1 = "1d"


class BacktestStatus(StrEnum):
    """回测任务状态枚举"""
    PENDING = "pending"    # 等待执行
    RUNNING = "running"    # 执行中
    SUCCESS = "success"    # 执行成功
    FAILED = "failed"      # 执行失败
    CANCELED = "canceled"  # 已取消
    DELETED = "deleted"    # 已删除

    @classmethod
    def visible_statuses(cls) -> list[str]:
        """
        前端可见/需要查询展示的状态（排除已删除）
        """
        return [
            cls.PENDING,
            cls.RUNNING,
            cls.SUCCESS,
            cls.FAILED,
            cls.CANCELED,
        ]


class MarketDataType(StrEnum):
    """行情数据类型枚举"""
    KLINE = "kline"


class BacktestFeeRate(StrEnum):
    """回测专用吃单费率（所有成交按 taker 计）。"""
    SPOT = "0.001"        # 0.10%
    FUTURES = "0.0005"    # 0.05%

    @property
    def decimal(self) -> Decimal:
        return Decimal(self.value)


def get_backtest_fee_rate(product_type: ProductType) -> Decimal:
    if product_type == ProductType.SPOT:
        return BacktestFeeRate.SPOT.decimal
    elif product_type == ProductType.USDT_FUTURES:
        return BacktestFeeRate.FUTURES.decimal
    
    raise ValueError(f"unsupported product_type: {product_type!r}")


# 单根1分钟K线毫秒数
M1_BAR_MS = 60 * 1000
# 预热所需M1 K线条数（固定12000条）
PREHEAT_M1_COUNT = 12000
# 总预热毫秒
PREHEAT_MS = PREHEAT_M1_COUNT * M1_BAR_MS

DEFAULT_BACKTEST_POSITION_MODE = PositionMode.HEDGE

DEFAULT_BACKTEST_FEE_RATE = DECIMAL_ZERO
