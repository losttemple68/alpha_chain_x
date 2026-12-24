# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from datetime import datetime
from sqlalchemy import Index,  DateTime
from sqlalchemy.orm import Mapped, mapped_column
from .base.strategy_profit_base import StrategyProfitBase


class StrategyProfitDaily(StrategyProfitBase):
    __tablename__ = "strategy_profit_daily"
    __table_args__ = (
        Index("ix_strategy_date", "strategy_id", "date", unique=True),
    )