# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from sqlalchemy import JSON, BigInteger, String, Text, Integer, Index
from sqlalchemy.orm import Mapped, mapped_column
from alpha_chain_x.models.enums.common import LogLevel
from .base.strategy_base_info import BaseSQLModel


class StrategyLog(BaseSQLModel):
    __tablename__ = "strategy_log"
    __table_args__ = (
        Index("idx_strategy_time", "strategy_id", "created_at"),
    )

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="操作用户ID")
    api_id: Mapped[int] = mapped_column(Integer, nullable=False, comment="交易所API账户ID")
    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False, comment="策略运行实例ID")

    log_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="日志分类类型 StrategyLogType")
    log_level: Mapped[str] = mapped_column(String(32), nullable=False, default=LogLevel.INFO.value, comment="日志级别 LogLevel")

    symbol: Mapped[str] = mapped_column(String(32), nullable=False, comment="交易对，如BTCUSDT")
    product_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="产品类型：现货/永续/交割")
    instance_status: Mapped[str] = mapped_column(String(32), nullable=False, comment="记录时策略状态 start/pause/stop")

    title: Mapped[str] = mapped_column(String(256), nullable=False, comment="日志简短标题，前端列表展示")
    message: Mapped[str] = mapped_column(Text, nullable=False, comment="日志详情文本")
    extra: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment="扩展结构化数据：订单、参数、异常堆栈等")

    def __repr__(self):
        return f"<StrategyLog instance={self.strategy_id} level={self.log_level} type={self.log_type}>"