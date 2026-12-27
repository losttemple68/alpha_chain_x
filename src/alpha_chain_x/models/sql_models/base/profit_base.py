# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from datetime import datetime
from decimal import Decimal
from sqlalchemy import DECIMAL, BigInteger, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.utils.common_utils import get_today_start
from .base_sql_model import BaseSQLModel


class ProfitBase(BaseSQLModel):
    """
    盈亏统计 公共抽象基类
    """
    __abstract__ = True

    user_id: Mapped[int] = mapped_column(BigInteger, nullable=False, comment="用户ID")
    # ===================== 当日数据 =====================
    profit_loss: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="当日交易所原始盈亏")
    calc_profit_loss: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="当日内部核算真实盈亏（现货/合约统一口径）")
    trading_fee: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="当日手续费")
    funding_fee: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="当日资金费")
    daily_turnover: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="当日成交额")

    # ===================== 累计数据 =====================
    total_profit_loss: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="累计交易所原始盈亏")
    total_calc_profit_loss: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="累计内部核算真实盈亏")
    total_trading_fee: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="累计总手续费")
    total_funding_fee: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="累计总资金费")
    cumulative_turnover: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="累计总成交额")

    # ===================== 账户数据 =====================
    current_asset: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="当前总资产")
    # 
    date: Mapped[datetime] = mapped_column(DateTime, nullable=False, comment="日期")

    def init_value(self):
        """回测数据不需要存入数据库，没有触发default值，所以需要手动初始化"""
        self.profit_loss = DECIMAL_ZERO
        self.calc_profit_loss = DECIMAL_ZERO
        self.trading_fee = DECIMAL_ZERO
        self.funding_fee = DECIMAL_ZERO
        self.daily_turnover = DECIMAL_ZERO

        self.total_profit_loss = DECIMAL_ZERO
        self.total_calc_profit_loss = DECIMAL_ZERO
        self.total_trading_fee = DECIMAL_ZERO
        self.total_funding_fee = DECIMAL_ZERO
        self.cumulative_turnover = DECIMAL_ZERO
        self.date = datetime.now()

    # ===================== 方法 =====================
    def update_profit_stat(
        self,
        raw_profit: Decimal,
        calc_profit: Decimal,
        trade_fee: Decimal,
        turnover: Decimal
    ):
        self._rollover_if_new_day()

        self.profit_loss = self.profit_loss or DECIMAL_ZERO
        self.calc_profit_loss = self.calc_profit_loss or DECIMAL_ZERO
        self.trading_fee = self.trading_fee or DECIMAL_ZERO
        self.daily_turnover = self.daily_turnover or DECIMAL_ZERO
        self.funding_fee = self.funding_fee or DECIMAL_ZERO

        self.total_profit_loss = self.total_profit_loss or DECIMAL_ZERO
        self.total_calc_profit_loss = self.total_calc_profit_loss or DECIMAL_ZERO
        self.total_trading_fee = self.total_trading_fee or DECIMAL_ZERO
        self.cumulative_turnover = self.cumulative_turnover or DECIMAL_ZERO

        self.profit_loss += raw_profit
        self.calc_profit_loss += calc_profit
        self.trading_fee += trade_fee
        self.daily_turnover += turnover

        self.total_profit_loss += raw_profit
        self.total_calc_profit_loss += calc_profit
        self.total_trading_fee += trade_fee
        self.cumulative_turnover += turnover

    def update_funding_fee(self, funding_fee: Decimal):
        self._rollover_if_new_day()
        # 当日
        self.funding_fee += funding_fee
        # 累计
        self.total_funding_fee += funding_fee

    def _rollover_if_new_day(self):
        today_dt = get_today_start()
        if self.date != today_dt:
            self.profit_loss = DECIMAL_ZERO
            self.calc_profit_loss = DECIMAL_ZERO
            self.trading_fee = DECIMAL_ZERO
            self.funding_fee = DECIMAL_ZERO
            self.daily_turnover = DECIMAL_ZERO
            self.date = today_dt