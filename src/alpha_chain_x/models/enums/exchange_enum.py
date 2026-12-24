# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from enum import StrEnum


class UserEventType(StrEnum):
    """账户事件类型"""
    ACCOUNT_UPDATE = "ACCOUNT_UPDATE"
    ORDER_TRADE_UPDATE = "ORDER_TRADE_UPDATE"
    FUNDING_FEE = "FUNDING_FEE"


class WsMethodCommon(StrEnum):
    """API方法"""
    ACCOUNT_POSITION = "ACCOUNT_POSITION"
    ERROR = "ERROR"


class Exchange(StrEnum):
    """交易所类型"""
    BINANCE = "BINANCE"


class QuoteCoin(StrEnum):
    USDT = "USDT"


class Symbol(StrEnum):
    BTCUSDT = "BTCUSDT"
    ETHUSDT = "ETHUSDT"
    BNBUSDT = "BNBUSDT"

    def base(self) -> str:
        """核心方法：从交易对获取 基础币种"""
        return self.removesuffix(QuoteCoin.USDT)

    def quote(self) -> str:
        """返回报价币种: USDT"""
        return QuoteCoin.USDT


class ProductType(StrEnum):
    """合约类型枚举"""
    SPOT = "SPOT"
    USDT_FUTURES = "USDT-FUTURES"


class PositionSide(StrEnum):
    LONG = "LONG"
    SHORT = "SHORT"
    BOTH = "BOTH"

    @classmethod
    def _missing_(cls, value):
        return cls.BOTH


class PositionMode(StrEnum):
    # 双向持仓模式
    HEDGE = "true"
    # 单向持仓模式
    ONE_WAY = "false"


class SubscribeType(StrEnum):
    TICKER = "ticker"
    KLINE = "kline"