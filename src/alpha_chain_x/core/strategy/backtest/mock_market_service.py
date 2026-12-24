# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from alpha_chain_x.core.strategy.base.trading_strategy import BaseTradingStrategy
from alpha_chain_x.core.strategy.service.market_service import MarketService
from alpha_chain_x.models.enums.backtest_enum import DEFAULT_BACKTEST_FEE_RATE, DEFAULT_BACKTEST_POSITION_MODE
from alpha_chain_x.models.pydantic_models.internal.exchange.market import ExchangeSymbolInfo


class MockMarketService(MarketService):
    
    def __init__(self, strategy: BaseTradingStrategy):
        super().__init__(strategy)
        self.symbol_info = self._build_default_symbol_info(strategy.symbol.value)
        self.position_mode = DEFAULT_BACKTEST_POSITION_MODE
        self._fee_rate = DEFAULT_BACKTEST_FEE_RATE

    async def initialize(self):
        """回测无需连 Redis/交易所"""
        self.logger.info(f"MockMarketService 初始化完成 | symbol_info={self.symbol_info}")

    @staticmethod
    def _build_default_symbol_info(symbol: str) -> ExchangeSymbolInfo:
        """构建回测默认的交易对元数据"""
        return ExchangeSymbolInfo(
            symbol=symbol,            # 动态传入当前策略的交易对
            price_precision=2,        # 价格精度
            quantity_precision=3,     # 数量精度
            step_size=Decimal("0.001"),
            min_qty=Decimal("0.001"),
            max_qty=Decimal("100000"),
            min_notional=Decimal("5"),
            tick_size=Decimal("0.01"),
            min_price=Decimal("0.01"),
            max_price=Decimal("1000000"),
        )

    async def _init_exchange_config(self):
        pass