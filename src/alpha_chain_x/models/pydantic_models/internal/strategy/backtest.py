# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, Field, computed_field, field_validator

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.backtest_enum import BacktestStatus, KlineInterval
from alpha_chain_x.models.pydantic_models.request.strategy.instance_request import StrategyRunningParams
from alpha_chain_x.models.pydantic_models.request.strategy.strategy_request import StrategyCommonParams, StrategyRunningBaseParmas


class BacktestBaseParams(BaseModel):
    """回测公共参数字段"""
    task_id: str = Field(..., description="回测任务唯一ID")
    job_status: BacktestStatus = Field(..., description="任务状态")
    interval: KlineInterval = Field(..., description="回测时间周期")
    start_ts: int = Field(..., description="回测开始时间戳(ms)")
    end_ts: int = Field(..., description="回测结束时间戳(ms)")

    class Config:
        from_attributes = True
        extra = "ignore"


class BacktestParams(BacktestBaseParams, StrategyRunningParams):
    """回测参数模型"""
    pass


class BacktestJobParams(BacktestBaseParams, StrategyRunningBaseParmas):
    """回测任务参数"""
    progress: float = Field(default=0.0, ge=0.0, le=1.0, description="回测进度(0~1)")

    @field_validator("progress", mode="before")
    @classmethod
    def _none_to_zero(cls, v):
        return 0.0 if v is None else v


class EquitySnapshot(BaseModel):
    """单条账户权益快照（原子级数据）"""
    timestamp: int
    price: Decimal

    # 多空持仓
    long_position: Decimal = DECIMAL_ZERO
    short_position: Decimal = DECIMAL_ZERO

    # 多空交易次数
    long_trade_count: int = 0
    short_trade_count: int = 0

    # 多空盈亏
    long_realized_pnl: Decimal = DECIMAL_ZERO
    short_realized_pnl: Decimal = DECIMAL_ZERO
    long_unrealized_pnl: Decimal = DECIMAL_ZERO
    short_unrealized_pnl: Decimal = DECIMAL_ZERO

    total_fee: Decimal = DECIMAL_ZERO
    total_funding_fee: Decimal = DECIMAL_ZERO

    class Config:
        arbitrary_types_allowed = True
        json_encoders = {Decimal: str}

    @property
    def net_position(self) -> Decimal:
        return self.long_position - self.short_position

    @property
    def total_trade_count(self) -> int:
        return self.long_trade_count + self.short_trade_count

    @property
    def total_realized_pnl(self) -> Decimal:
        return self.long_realized_pnl + self.short_realized_pnl

    @property
    def total_unrealized_pnl(self) -> Decimal:
        return self.long_unrealized_pnl + self.short_unrealized_pnl

    @property
    def total_pnl(self) -> Decimal:
        return (
            self.total_realized_pnl
            + self.total_unrealized_pnl
            - self.total_fee
            - self.total_funding_fee
        )


class EquityCurve(BaseModel):
    """完整账户权益曲线"""
    initial_capital: Decimal = Field(..., description="初始资金")
    snapshots: List[EquitySnapshot] = Field(default_factory=list, description="所有权益快照")

    @computed_field
    @property
    def snapshot_count(self) -> int:
        """快照总条数（序列化时自动输出）"""
        return len(self.snapshots)

    def get_last_equity(self) -> Decimal:
        """获取最新账户总权益"""
        if not self.snapshots:
            return self.initial_capital

        last = self.snapshots[-1]
        return self.initial_capital + last.total_pnl

    class Config:
        arbitrary_types_allowed = True
        json_encoders = {Decimal: str}


class BacktestReport(BaseModel):
    """
    回测报告指标模型
    对应 BacktestMetrics.calc_metrics() 返回的所有字段
    可直接入库、接口返回、JSON序列化
    """
    # 时间
    start_time: Optional[datetime] = Field(None, description="回测开始时间")
    end_time: Optional[datetime] = Field(None, description="回测结束时间")

    # 收益类
    total_return_pct: Optional[Decimal] = Field(None, description="总收益率(%)")
    annual_return_pct: Optional[Decimal] = Field(None, description="年化收益率(%)")
    daily_return_pct: Optional[Decimal] = Field(None, description="日均收益率(%)")
    initial_equity: Optional[Decimal] = Field(None, description="初始权益")
    final_equity: Optional[Decimal] = Field(None, description="最终权益")

    long_realized_pnl: Optional[Decimal] = Field(None, description="多头已实现盈亏")
    short_realized_pnl: Optional[Decimal] = Field(None, description="空头已实现盈亏")
    total_realized_pnl: Optional[Decimal] = Field(None, description="总已实现盈亏")
    long_unrealized_pnl: Optional[Decimal] = Field(None, description="多头未实现盈亏")
    short_unrealized_pnl: Optional[Decimal] = Field(None, description="空头未实现盈亏")
    total_unrealized_pnl: Optional[Decimal] = Field(None, description="总未实现盈亏")

    # 手续费
    total_fee: Optional[Decimal] = Field(None, description="总手续费")
    total_funding_fee: Optional[Decimal] = Field(None, description="总资金费")

    # 风险类
    max_drawdown_pct: Optional[Decimal] = Field(None, description="最大回撤(%)")
    max_drawdown_recovery_days: Optional[int] = Field(None, description="最大回撤恢复天数")
    annual_volatility_pct: Optional[Decimal] = Field(None, description="年化波动率(%)")
    max_consecutive_loss: Optional[int] = Field(None, description="最大连续亏损次数")

    # 风险调整收益
    sharpe_ratio: Optional[Decimal] = Field(None, description="夏普比率")
    calmar_ratio: Optional[Decimal] = Field(None, description="卡玛比率")
    return_drawdown_ratio: Optional[Decimal] = Field(None, description="收益回撤比")

    # 交易类
    win_rate_pct: Optional[Decimal] = Field(None, description="胜率(%)")
    profit_factor: Optional[Decimal] = Field(None, description="盈亏比")
    trade_count: Optional[int] = Field(None, description="交易次数")


# 回测进度消息
class BacktestProgressMessage(BaseModel):
    task_id: str
    progress: float


# 回测完成结果消息
class BacktestResultMessage(BaseModel):
    task_id: str
    status: BacktestStatus
    result: dict
