# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from decimal import Decimal
from sqlalchemy import DECIMAL, String
from sqlalchemy.orm import Mapped, mapped_column
from alpha_chain_x.core.constants import DECIMAL_ZERO
from .profit_base import ProfitBase


class StrategyProfitBase(ProfitBase):
    """策略专属：只有策略才需要 初始资金、回撤"""
    __abstract__ = True

    strategy_id: Mapped[str] = mapped_column(String(64), nullable=False, comment='实例唯一ID, 对外暴露')

    # 策略独有核心字段
    initial_capital: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), nullable=False, comment="策略初始资金")
    current_asset: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="当前总资产")
    peak_asset: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="历史资产峰值")
    drawdown_rate: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="回撤率")
    max_drawdown_rate: Mapped[Decimal] = mapped_column(DECIMAL(24, 8), default=0, comment="历史最大回撤")

    def init_value(self):
        super().init_value()
        self.current_asset = DECIMAL_ZERO
        self.peak_asset = DECIMAL_ZERO
        self.drawdown_rate = DECIMAL_ZERO
        self.max_drawdown_rate = DECIMAL_ZERO

    def calculate_asset_and_drawdown(self) -> None:
        """
        自动计算并更新：
        1. 当前总资产 = 初始资金 + 累计盈亏
        2. 历史资产峰值
        3. 当前回撤率
        4. 历史最大回撤
        """
        # 1. 计算当前总资产
        self.current_asset = self.initial_capital + self.total_profit_loss

        # 2. 更新历史资产峰值（取最大）
        if self.current_asset > self.peak_asset:
            self.peak_asset = self.current_asset

        # 3. 计算回撤率（正数，无回撤则为 0）
        if self.peak_asset > 0:
            self.drawdown_rate = (self.peak_asset - self.current_asset) / self.peak_asset
        else:
            self.drawdown_rate = Decimal(0)

        # 确保回撤不会为负数
        if self.drawdown_rate < 0:
            self.drawdown_rate = Decimal(0)

        # 4. 更新历史最大回撤
        if self.drawdown_rate > self.max_drawdown_rate:
            self.max_drawdown_rate = self.drawdown_rate

    def calculate_return_rate(self) -> Decimal:
        """
        计算策略收益率
        收益率 = 累计盈亏 / 初始资金
        """
        if not self.initial_capital or self.initial_capital == Decimal(0):
            return DECIMAL_ZERO
        
        return self.total_profit_loss / self.initial_capital