# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import List, Optional
from pydantic import BaseModel, Field
from alpha_chain_x.models.pydantic_models.internal.strategy.backtest import BacktestJobParams, EquityCurve, EquitySnapshot


class SymbolTimeRange(BaseModel):
    """单个标的的回测支持时间范围"""
    symbol: str = Field(..., description="标的代码")
    exchange: str = Field(..., description="交易所")
    interval: str = Field(..., description="周期")
    start_ts: int = Field(..., description="有效起始毫秒时间戳")
    end_ts: int = Field(..., description="有效结束毫秒时间戳")
    start_date: str = Field(..., description="起始时间字符串，例如 2026-09-22 20:00:00")
    end_date: str = Field(..., description="结束时间字符串")


class BacktestTimeRangeResponse(BaseModel):
    """回测支持的时间范围"""
    symbol_ranges: list[SymbolTimeRange] = Field(
        default_factory=list,
        description="各标的的可用时间范围列表；为空表示使用全局范围"
    )


class BacktestJobListResponse(BaseModel):
    """回测任务列表响应结构体（对外暴露）"""
    total: int = Field(..., description="记录总数")
    items: List[BacktestJobParams] = Field(default_factory=list, description="回测任务列表")

    class Config:
        from_attributes = True
        extra = "ignore"

class BacktestResultResponse(BaseModel):
    """回测结果记录（对应 backtest_record 表）"""
    task_id: str = Field(description="回测任务唯一ID")
    equity_curve: Optional[EquityCurve] = Field(
        default=None,
        description="净值曲线"
    )

    class Config:
        from_attributes = True