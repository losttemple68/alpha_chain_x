# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from typing import List
from decimal import Decimal
from alpha_chain_x.core.indicators.adx import adx_series, calculate_adx_di
from alpha_chain_x.core.indicators.rsi import calculate_rsi, rsi_series
from alpha_chain_x.models.enums.strategy_enums import IndicatorConst
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import ADXResult
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline
from alpha_chain_x.core.indicators.atr import calculate_atr, calculate_atr_series


class IndicatorEngine:
    """
    指标计算引擎
    """
    @staticmethod
    def atr(klines: List[Kline], period: int = IndicatorConst.ATR_DEFAULT) -> Decimal:
        """计算 ATR 指标值，返回最新一根K线对应的 ATR 值"""
        return calculate_atr(klines, period)


    @staticmethod
    def atr_series(klines: List[Kline], period: int = IndicatorConst.ATR_DEFAULT) -> List[Decimal]:
        """计算 ATR 系列值，返回与 klines 对应的 ATR 列表，前期不足部分为 Decimal('0')"""
        return calculate_atr_series(klines, period)


    @staticmethod
    def adx_all(klines: List[Kline], period: int = IndicatorConst.ADX_DEFAULT) -> ADXResult:
        """计算 ADX 指标值，返回最新一根K线对应的 ADX 值"""
        return calculate_adx_di(klines, period)


    @staticmethod
    def adx_all_series(klines: List[Kline], period: int = IndicatorConst.ADX_DEFAULT) -> List[ADXResult]:
        """计算 ADX 系列值，返回与 klines 对应的 ADX 列表，前期不足部分为 ADXResult(Decimal('0'), Decimal('0'))"""
        return adx_series(klines, period)


    @staticmethod
    def rsi(klines: List[Kline], period: int = IndicatorConst.RSI_DEFAULT) -> Decimal:
        """计算 RSI 指标值"""
        return calculate_rsi(klines, period)
    

    @staticmethod
    def rsi_series(klines: List[Kline], period: int = IndicatorConst.RSI_DEFAULT) -> List[Decimal]:
        """计算 RSI 系列值，返回与 klines 对应的 RSI 列表，前期不足部分为 Decimal('0')"""
        return rsi_series(klines, period)