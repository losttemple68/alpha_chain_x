# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from alpha_chain_x.core.constants import DECIMAL_ZERO
from pydantic import BaseModel, Field
from collections import defaultdict
from decimal import Decimal
from typing import Dict
from alpha_chain_x.models import SymbolIndicatorHistory

# ======================== 指标专用 Model ========================
class ADXResult(BaseModel):
    adx: Decimal = DECIMAL_ZERO
    plus_di: Decimal = DECIMAL_ZERO
    minus_di: Decimal = DECIMAL_ZERO

 
class SingleIntervalIndicators(BaseModel):
    """单周期指标（1m/4h/1d 等）"""
    ATR: Decimal = Field(default_factory=lambda: Decimal('0'))
    ATR_AVG: Decimal = Field(default_factory=lambda: Decimal('0'))
    adx_result: ADXResult = Field(default_factory=lambda: ADXResult())
    RSI_24: Decimal = Field(default_factory=lambda: Decimal('0'))       # 对齐币安24根线
    PRICE_CHANGE: Decimal = Field(default_factory=lambda: Decimal('0'))
    timestamp: int = Field(default=0)
    @property
    def adx(self) -> Decimal:
        return self.adx_result.adx

    @property
    def plus_di(self) -> Decimal:
        return self.adx_result.plus_di

    @property
    def minus_di(self) -> Decimal:
        return self.adx_result.minus_di


class SymbolIndicators(BaseModel):
    """一个交易对的所有周期指标"""
    m1: SingleIntervalIndicators = Field(default_factory=SingleIntervalIndicators)
    h1: SingleIntervalIndicators = Field(default_factory=SingleIntervalIndicators)
    h4: SingleIntervalIndicators = Field(default_factory=SingleIntervalIndicators)

    def to_flat_dict(self) -> Dict[str, str]:
        """转换成 Redis 友好的扁平字符串字典，全周期+全套ADX指标平铺"""
        def pack_prefix(prefix: str, data: SingleIntervalIndicators) -> Dict[str, str]:
            """内部工具函数：单周期指标批量扁平化"""
            return {
                f"{prefix}_ATR": str(data.ATR),
                f"{prefix}_ATR_AVG": str(data.ATR_AVG),
                f"{prefix}_ADX": str(data.adx),
                f"{prefix}_PLUS_DI": str(data.plus_di),
                f"{prefix}_MINUS_DI": str(data.minus_di),
                f"{prefix}_RSI_24": str(data.RSI_24),
                f"{prefix}_PRICE_CHANGE": str(data.PRICE_CHANGE),
                f"{prefix}_ts": str(data.timestamp),
            }

        flat = {}
        flat.update(pack_prefix("m1", self.m1))
        flat.update(pack_prefix("h1", self.h1))
        flat.update(pack_prefix("h4", self.h4))
        return flat


    @classmethod
    def from_db_records(cls, records: list["SymbolIndicatorHistory"]) -> Dict[int, "SymbolIndicators"]:
        """
        批量DB时序记录 -> 按kline_ts分组，生成 {kline_ts: SymbolIndicators}
        输入：多条不同interval、同/不同时间戳的SymbolIndicatorHistory
        输出：每个时间戳对应一套完整4周期SymbolIndicators
        """
        from src.alpha_chain_x.workers.init_market import KlineInterval
        ts_group: Dict[int, Dict[str, SingleIntervalIndicators]] = defaultdict(dict)

        for row in records:
            # 将单条DB记录转为单周期指标对象
            single = SingleIntervalIndicators(
                ATR=row.atr,
                ATR_AVG=row.atr_avg,
                adx_result=ADXResult(adx=row.adx, plus_di=row.plus_di, minus_di=row.minus_di),
                RSI_24=row.rsi24,
                PRICE_CHANGE=row.price_change,
                timestamp=row.kline_ts
            )
            ts_group[row.kline_ts][row.interval.lower()] = single

        result_map: Dict[int, SymbolIndicators] = {}
        for ts, interval_data in ts_group.items():
            item = SymbolIndicators()
            if KlineInterval.M1 in interval_data:
                item.m1 = interval_data[KlineInterval.M1]
            if KlineInterval.H1 in interval_data:
                item.h1 = interval_data[KlineInterval.H1]
            if KlineInterval.H4 in interval_data:
                item.h4 = interval_data[KlineInterval.H4]

            result_map[ts] = item

        return result_map