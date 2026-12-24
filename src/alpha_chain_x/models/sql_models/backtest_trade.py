# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import Index
from alpha_chain_x.models.sql_models.strategy_trade import StrategyTradeBase


class BacktestTrade(StrategyTradeBase):
    __tablename__ = "backtest_trade"

    # ✅ 正确：用 task_id 关联
    task_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("backtest_job.task_id"), index=True, comment="回测任务ID"
    )

    __table_args__ = (
        Index('ix_backtest_strategy_symbol', 'task_id', 'strategy_id', 'symbol'),
        Index('ix_backtest_trade_time', 'task_id', 'trade_time'),
        Index('ix_backtest_order_id', 'task_id', 'order_id'),
    )

    @classmethod
    def from_order_data(cls, strategy_id: str, user_id:int, task_id: str, data):
        kwargs = cls._from_common(strategy_id, user_id, data)
        return cls(task_id=task_id, **kwargs)