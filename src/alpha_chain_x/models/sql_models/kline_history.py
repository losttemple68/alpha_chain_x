# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from datetime import datetime
from decimal import Decimal
from sqlalchemy import DateTime, String, DECIMAL, BIGINT, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column

from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline
from .base.base_sql_model import BaseSQLModel


class KlineHistory(BaseSQLModel):
    __tablename__ = "kline_history"

    exchange: Mapped[str] = mapped_column(String(32), comment="交易所")
    symbol: Mapped[str] = mapped_column(String(64), comment="交易对")
    interval: Mapped[str] = mapped_column(String(16), comment="K线周期 1m/5m/1h/1d")

    open_time: Mapped[int] = mapped_column(BIGINT, comment="开始时间(毫秒)")
    open_datetime: Mapped[datetime] = mapped_column(DateTime, comment="开始时间")
    close_time: Mapped[int | None] = mapped_column(BIGINT, nullable=True, comment="结束时间(毫秒)")
    close_datetime: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="结束时间")

    open: Mapped[Decimal] = mapped_column(DECIMAL(36, 18), comment="开盘价")
    high: Mapped[Decimal] = mapped_column(DECIMAL(36, 18), comment="最高价")
    low: Mapped[Decimal] = mapped_column(DECIMAL(36, 18), comment="最低价")
    close: Mapped[Decimal] = mapped_column(DECIMAL(36, 18), comment="收盘价")

    volume: Mapped[Decimal | None] = mapped_column(DECIMAL(36, 18), default=0, nullable=True, comment="成交量")

    __table_args__ = (
        # 唯一索引：防重
        UniqueConstraint("exchange", "symbol", "interval", "open_time", name="uk_kline_unique"),
        # 查询索引：回测加速
        Index("idx_kline_query", "exchange", "symbol", "interval", "open_time")
    )

    def to_kline(self) -> Kline:
        return Kline(
            open_time=self.open_time,
            open=self.open,
            high=self.high,
            low=self.low,
            close=self.close,
            volume=self.volume or Decimal(0),  # 兼容volume nullable
            close_time=self.close_time
        )