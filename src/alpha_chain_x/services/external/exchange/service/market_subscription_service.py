# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from typing import Any, Dict, List, Optional, Type
from alpha_chain_x.models.enums.exchange_enum import Exchange, ProductType
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.services.external.exchange.subscription.market.binance_market_subscriber import BinanceMarketSubscriber


class MarketSubscriptionService:
    """
    行情数据订阅服务（单例）
    提供：行情数据订阅
    """
    _instance: Optional["MarketSubscriptionService"] = None
    # 行情类订阅（价格、K线、ticker）
    EXCHANGE_MARKET_CLASS: Dict[Exchange, Type] = {
        Exchange.BINANCE: BinanceMarketSubscriber
    }

    def __new__(cls, *args: Any, **kwargs: Any) -> "MarketSubscriptionService":
        if cls._instance is None:
            cls._instance = super().__new__(cls)

        return cls._instance

    def __init__(self) -> None:
        if hasattr(self, "_initialized"):
            return
        
        self._initialized = True
        self._subscribe_lock = asyncio.Lock()

    async def subscribe_futures_ticker(
        self,
        exchange: Exchange,
        product_type: ProductType,
        symbols: List[str]
    ) -> bool:
        """订阅合约行情Ticker, 用于网格策略判断趋势、波动率、价格"""
        async with self._subscribe_lock:
            try:
                sub_cls = self.EXCHANGE_MARKET_CLASS.get(exchange)
                if not sub_cls:
                    logger.error(f"不支持交易所：{exchange}")
                    return False

                instance = sub_cls(product_type, symbols)
                return await instance.subscribe_market_data()
            except Exception as e:
                logger.exception(f"subscribe_futures_ticker 异常：{e}")
                return False

    async def subscribe_futures_kline(
        self,
        exchange: Exchange,
        product_type: ProductType,
        symbols: List[str]
    ) -> bool:
        """订阅合约行情K线, 用于网格策略判断趋势、波动率、价格"""
        async with self._subscribe_lock:
            try:
                sub_cls = self.EXCHANGE_MARKET_CLASS.get(exchange)
                if not sub_cls:
                    logger.error(f"不支持交易所：{exchange}")
                    return False
                instance = sub_cls(product_type, symbols)
                return await instance.subscribe_kline_data()
            except Exception as e:
                logger.exception(f"subscribe_futures_kline 异常：{e}")
                return False