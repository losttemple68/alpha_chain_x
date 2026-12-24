# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import Index
from .base.strategy_profit_base import StrategyProfitBase


class StrategyProfitSummary(StrategyProfitBase):
    __tablename__ = "strategy_profit_summary"
    __table_args__ = (
        Index("ix_strategy_id", "strategy_id", unique=True),
    )