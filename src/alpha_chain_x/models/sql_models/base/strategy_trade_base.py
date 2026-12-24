# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import BigInteger, Boolean, String, DECIMAL
from .base_sql_model import BaseSQLModel
from alpha_chain_x.models.pydantic_models.internal.exchange.binance import OrderUpdateData


class StrategyTradeBase(BaseSQLModel):
    """
    订单表 & 仓位流水表 公共字段抽象基类
    """
    __abstract__ = True

    # ===================== 基础信息 =====================
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False, comment='策略id')
    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="用户ID")
    symbol: Mapped[str] = mapped_column(String(32), nullable=False, index=True, comment="交易对 BTC/USDT")
    position_side: Mapped[str] = mapped_column(String(10), nullable=False, comment="持仓方向 LONG/SHORT")
    is_close: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="是否平仓操作")
    trade_time: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, comment="成交时间戳(毫秒)")

    # ===================== 订单标识 =====================
    order_id: Mapped[str | None] = mapped_column(String(128), index=True, comment="交易所订单ID")
    client_order_id: Mapped[str | None] = mapped_column(String(128), index=True, comment="客户端订单ID")

    # ===================== 价格信息 =====================
    order_price: Mapped[Decimal] = mapped_column(DECIMAL(24,8), nullable=False, comment="委托价格")
    avg_fill_price: Mapped[Decimal] = mapped_column(DECIMAL(24,8), default=0, comment="平均成交价格")

    # ===================== 数量信息 =====================
    executed_qty: Mapped[Decimal] = mapped_column(DECIMAL(24,8), default=0, comment="累计成交数量")

    # ===================== 费用 ========================
    trade_fee: Mapped[Decimal] = mapped_column(DECIMAL(24,8), default=0, comment="手续费")
    fee_currency: Mapped[str | None] = mapped_column(String(10), comment="手续费币种")

    # ===================== 盈亏 ========================
    realized_pnl: Mapped[Decimal] = mapped_column(DECIMAL(24,8), default=0, comment="已实现盈亏")

    @classmethod
    def _from_common(cls, strategy_id: str, user_id: int, data: OrderUpdateData):
        """
        公共字段解析
        """
        return {
            "strategy_id": strategy_id,
            "user_id": user_id,
            "symbol": data.symbol,
            "position_side": data.position_side,
            "is_close": data.is_close,
            "trade_time": data.trade_time,

            "order_id": str(data.order_id),
            "client_order_id": data.client_order_id,

            "order_price": data.order_price,
            "avg_fill_price": data.avg_fill_price,

            "executed_qty": data.executed_qty,

            "trade_fee": data.trade_fee,
            "fee_currency": data.fee_currency,
            "realized_pnl": data.realized_pnl,
        }