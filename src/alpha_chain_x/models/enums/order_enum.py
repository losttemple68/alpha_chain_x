# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.core.enums import BaseEnum
from enum import StrEnum


class OrderSide(StrEnum):
    """交易方向"""
    BUY  = "BUY"
    SELL = "SELL"


class OrderType(BaseEnum, StrEnum):
    """订单类型"""
    MARKET = "MARKET"   # 市价
    LIMIT = "LIMIT"     # 限价


class OrderIncreaseType(BaseEnum, StrEnum):
    """订单类型"""
    RATIO = "RATIO"
    AMOUNT = "AMOUNT"


class OrderStatus(StrEnum):
    """订单状态枚举"""
    NEW = "NEW"                             # 新订单
    PARTIALLY_FILLED = "PARTIALLY_FILLED"   # 部分成交
    FILLED = "FILLED"                       # 完全成交
    CANCELED = "CANCELED"                   # 已取消
    EXPIRED = "EXPIRED"                     # 已过期
    EXPIRED_IN_MATCH = "EXPIRED_IN_MATCH"   # 匹配中过期（特殊状态）

    @classmethod
    def is_final(cls, status: str) -> bool:
        """判断订单是否终态"""
        return status in [cls.FILLED, cls.CANCELED, cls.EXPIRED]

    @classmethod
    def priority(cls, status: str) -> int:
        """状态推进优先级：终态 > 部分成交 > 新单"""
        return {
            cls.NEW: 0,
            cls.PARTIALLY_FILLED: 1,
            cls.EXPIRED_IN_MATCH: 2,
            cls.FILLED: 3,
            cls.CANCELED: 3,
            cls.EXPIRED: 3,
        }.get(status, -1)


class OrderOperateType(StrEnum):
    OPEN = "open"        # 开仓
    CLOSE = "close"      # 平仓
    CANCEL = "cancel"    # 撤单