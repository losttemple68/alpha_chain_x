# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import BigInteger, String, JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from .base.strategy_base_info import BaseSQLModel
from alpha_chain_x.utils.serializers import create_pydantic_from_orm

class BacktestRecord(BaseSQLModel):
    __tablename__ = "backtest_record"

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="用户ID")
    task_id: Mapped[str] = mapped_column(
        String(64), 
        ForeignKey("backtest_job.task_id"), 
        unique=True, 
        index=True, 
        comment="回测任务唯一ID（业务关联）"
    )

    equity_curve: Mapped[dict] = mapped_column(JSON, comment="净值曲线")


BacktestRecordSchema = create_pydantic_from_orm(BacktestRecord, "BacktestRecordSchema")