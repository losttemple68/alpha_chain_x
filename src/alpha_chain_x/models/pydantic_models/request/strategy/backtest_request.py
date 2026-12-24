# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from pydantic import Field
from alpha_chain_x.models.enums.exchange_enum import Exchange
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.pydantic_models.request.strategy.strategy_request import StrategyCommonParams


class BacktestTaskCreateRequest(StrategyCommonParams):
    start_ts: int = Field(..., description="开始时间戳(秒)")
    end_ts: int = Field(..., description="结束时间戳(秒)")
    interval: KlineInterval = Field(..., description="K线间隔")
    limit: int = Field(..., description="K线数量")
    exchange: Exchange = Field(Exchange.BINANCE, description="交易所")