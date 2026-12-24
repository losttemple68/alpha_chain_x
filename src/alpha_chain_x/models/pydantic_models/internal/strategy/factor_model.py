# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.


from decimal import Decimal
from typing import Dict, Optional
from pydantic import BaseModel, Field

from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.enums.backtest_enum import KlineInterval


class FactorConfig(BaseModel):
    """因子统一配置，支持日志开关控IO损耗"""
    # 计算1分钟级别基础指标（涨跌幅、ATR）所需最少M1 K线数量
    min_m1_bar: int = 60
    # 计算1小时级别基础指标（涨跌幅、ATR）所需最少H1聚合K线数量
    min_h1_bar: int = 30
    # 计算4小时级别基础指标（涨跌幅、ATR）所需最少H4聚合K线数量
    min_h4_bar: int = 20

    # H1周期计算趋势类指标（RSI24、ADX）所需最少H1K线，趋势指标对样本量要求更高
    h1_trend_min_bar: int = 30
    # H4周期计算趋势类指标（RSI24、ADX）所需最少H4K线，趋势指标对样本量要求更高
    h4_trend_min_bar: int = 30
    # 1天级计算趋势类指标（RSI24、ADX）所需最少D1K线，趋势指标对样本量要求更高
    d1_trend_min_bar: int = 14

    interval_sec_map: Dict[KlineInterval, int] = Field(
        default_factory=lambda: {
            KlineInterval.H1: 3600,
            KlineInterval.H4: 4 * 3600,
            KlineInterval.D1: 24 * 3600
        }
    )
    verbose_log: bool = False
    enable_d1_calc: bool = False  # 新增：是否开启日线D1聚合&指标计算，有bug后面优化


class AggBarState:
    """统一增量聚合临时状态结构体，给H1/H4/D1共用"""
    window_end: int = 0
    window_start: int = 0
    count: int = 0
    open: Optional[Decimal] = None
    high: Optional[Decimal] = None
    low: Optional[Decimal] = None
    close: Optional[Decimal] = None
    volume: Decimal = DECIMAL_ZERO
    open_time: int = 0
    close_time: Optional[int] = None
