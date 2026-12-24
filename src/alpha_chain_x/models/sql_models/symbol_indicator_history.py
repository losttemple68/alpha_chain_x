# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from datetime import datetime
from sqlalchemy import DateTime, String, Numeric, BigInteger
from sqlalchemy.orm import Mapped, mapped_column
from .base.base_sql_model import BaseSQLModel
from sqlalchemy import UniqueConstraint
from decimal import Decimal


class SymbolIndicatorHistory(BaseSQLModel):
    """单周期K线对应因子时序表，用于历史回测"""
    __tablename__ = "symbol_indicator_history"

    exchange: Mapped[str] = mapped_column(String(36), nullable=False, comment="交易所 BINANCE/BITGET")
    symbol: Mapped[str] = mapped_column(String(64), nullable=False, comment="交易对 BTCUSDT")
    interval: Mapped[str] = mapped_column(String(8), nullable=False, comment="周期 M1/H1/H4/D1")
    kline_ts: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="K线open_time毫秒戳")
    kline_datetime: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="kline_ts对应可读时间，方便查库")
    
    atr: Mapped[Decimal] = mapped_column(Numeric(30, 10), default=0, comment="ATR，D1固定0")
    atr_avg: Mapped[Decimal] = mapped_column(Numeric(30, 10), default=0, comment="ATR均值，D1固定0")
    rsi24: Mapped[Decimal] = mapped_column(Numeric(30, 10), default=0, comment="RSI24")
    adx: Mapped[Decimal] = mapped_column(Numeric(30, 10), default=0, comment="ADX")
    plus_di: Mapped[Decimal] = mapped_column(Numeric(30, 10), default=0, comment="+DI")
    minus_di: Mapped[Decimal] = mapped_column(Numeric(30, 10), default=0, comment="-DI")
    price_change: Mapped[Decimal] = mapped_column(Numeric(30, 10), default=0, comment="涨跌幅")

    __table_args__ = (
        UniqueConstraint("exchange", "symbol", "interval", "kline_ts", name="uk_ind_ex_sym_int_ts"),
    )