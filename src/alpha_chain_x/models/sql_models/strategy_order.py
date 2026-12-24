# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from alpha_chain_x.models.pydantic_models.internal.exchange.binance import OrderUpdateData
from sqlalchemy import String, DECIMAL, Index
from sqlalchemy.orm import Mapped, mapped_column
from .base.strategy_trade_base import StrategyTradeBase


class StrategyOrder(StrategyTradeBase):
    """策略订单表（存储所有订单：新建、部分成交、完全成交、撤单、拒单）"""
    __tablename__ = "strategy_order"

    # ===================== 委托数量（订单表独有） =====================
    order_qty: Mapped[Decimal] = mapped_column(DECIMAL(24,8), nullable=False, comment="委托数量")
    # ===================== 数量信息 =====================
    fill_qty: Mapped[Decimal] = mapped_column(DECIMAL(24,8), default=0, comment="本次成交数量")
    # ===================== 订单状态 & 类型（订单独有） =====================
    order_status: Mapped[str] = mapped_column(String(32), nullable=False, comment="订单状态 NEW/PARTIALLY_FILLED/FILLED/CANCELED/REJECTED")
    order_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="订单类型 LIMIT/MARKET/STOP")

    __table_args__ = (
        Index('ix_strategy_symbol_status', 'strategy_id', 'symbol', 'order_status'),
        Index('ix_strategy_order_time', 'strategy_id', 'trade_time'),
    )


    @classmethod
    def from_order_data(
        cls,
        strategy_id: str,
        user_id: int,
        data: OrderUpdateData
    ) -> "StrategyOrder":
        # 取公共字段
        kwargs = cls._from_common(strategy_id, user_id, data)

        # 添加自己独有的字段
        kwargs.update({
            "order_qty": data.order_qty,
            "fill_qty": data.fill_qty,
            "order_status": data.order_status,
            "order_type": data.order_type,
        })

        return cls(**kwargs)