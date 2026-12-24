# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import String, BigInteger
from sqlalchemy.orm import Mapped, mapped_column
from alpha_chain_x.models.sql_models.base.strategy_base_info import StrategyBaseInfo
from alpha_chain_x.models.enums.backtest_enum import BacktestStatus, KlineInterval


class BacktestJob(StrategyBaseInfo):
    """
    回测任务（存入数据库）
    对应表：backtest_job
    """
    __tablename__ = "backtest_job"
    task_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, comment="回测任务唯一ID")
    interval: Mapped[KlineInterval] = mapped_column(String(16), index=True, comment="K线周期")

    job_status: Mapped[BacktestStatus] = mapped_column(
        String(16), default=BacktestStatus.PENDING, index=True, comment="任务状态"
    )
    start_ts: Mapped[int] = mapped_column(BigInteger, index=True, comment="回测开始时间（秒级时间戳）")
    end_ts: Mapped[int] = mapped_column(BigInteger, index=True, comment="回测结束时间（秒级时间戳）")