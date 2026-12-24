# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import Index
from  .base.strategy_trade_base import StrategyTradeBase
from alpha_chain_x.models.pydantic_models.internal.exchange.binance import OrderUpdateData


class StrategyTrade(StrategyTradeBase):
    """策略成交记录表（真实逐笔成交，计算持仓的唯一依据）"""
    __tablename__ = "strategy_trade"


    __table_args__ = (
        # 1. 【计算持仓核心索引】策略 + 交易对 + 方向
        Index('ix_strategy_symbol_side', 'strategy_id', 'symbol', 'position_side'),
        # 2. 策略 + 时间(统计、导出)
        Index('ix_strategy_trade_time', 'strategy_id', 'trade_time'),
        # 3. 关联订单查询
        Index('ix_order_id', 'order_id'),
    )


    @classmethod
    def from_order_data(
        cls,
        strategy_id: str,
        user_id: int,
        data: OrderUpdateData
    ) -> "StrategyTrade":
        # 直接用公共字段
        kwargs = cls._from_common(strategy_id, user_id, data)
        return cls(**kwargs)