# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

from __future__ import annotations
from typing import TYPE_CHECKING, Optional
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import ADXResult, SymbolIndicators
from alpha_chain_x.models.pydantic_models.internal.strategy.grid_models import GRID_PROFILE_MAP

if TYPE_CHECKING:
    from alpha_chain_x.core.strategy.base.trading_strategy import BaseTradingStrategy

from decimal import Decimal
from redis.asyncio import Redis
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.enums.common import RedisDB
from alpha_chain_x.models.enums.grid_enums import GridConst
from alpha_chain_x.models.enums.strategy_enums import (
    PositionDeviationLimit,
    IndicatorType, RsiThreshold,
    TpConvergeRatio
)


class FactorService:
    def __init__(self, strategy: BaseTradingStrategy):
        self.exchange = strategy.exchange
        self.symbol = strategy.symbol
        self.logger = strategy.logger
        self.product_type = strategy.product_type
        self._redis: Optional[Redis] = None
        self.current_indicators: SymbolIndicators = SymbolIndicators()

    @property
    def indicators(self) -> SymbolIndicators:
        return self.current_indicators

    async def _get_redis(self):
        if not self._redis:
            self._redis = await get_redis_client(RedisDB.MARKET)
        return self._redis

    # ===================== 核心封装：一次读取，全类复用 =====================
    async def fetch_all_indicators(self) -> bool:
        """策略层调用：从Redis一次性拉取全量指标快照"""
        try:
            redis = await self._get_redis()
            if not redis:
                self.logger.warning("Redis客户端为空，返回空指标实例")
                return False

            key = RedisKeyPatterns.INDICATOR_DATA.format(
                exchange=self.exchange,
                symbol=self.symbol,
            )
            data = await redis.get(key)
            if not data:
                return False

            self.current_indicators = SymbolIndicators.model_validate_json(data)
            return True
        except Exception as e:
            self.logger.exception(f"获取指标失败: {str(e)}")
            return False

    # ===================== 基础指标接口 =====================
    def get(self, indicator: IndicatorType, interval: KlineInterval) -> Decimal:
        indicators = self.current_indicators

        interval_map = {
            KlineInterval.M1: indicators.m1,
            KlineInterval.H1: indicators.h1,
            KlineInterval.H4: indicators.h4,
        }
        interval_indicators = interval_map.get(interval)
        if not interval_indicators:
            return DECIMAL_ZERO

        indicator_map = {
            IndicatorType.RSI_24: interval_indicators.RSI_24,
            IndicatorType.ADX: interval_indicators.adx,
            IndicatorType.ATR: interval_indicators.ATR,
            IndicatorType.ATR_AVG: interval_indicators.ATR_AVG,
            IndicatorType.PRICE_CHANGE: interval_indicators.PRICE_CHANGE,
        }
        return indicator_map.get(indicator, DECIMAL_ZERO)

    def rsi(self, interval: KlineInterval, type: IndicatorType = IndicatorType.RSI_24) -> Decimal:
        return self.get(type, interval)

    def adx(self, interval: KlineInterval) -> Decimal:
        return self.get(IndicatorType.ADX, interval)

    def atr(self, interval: KlineInterval) -> Decimal:
        return self.get(IndicatorType.ATR, interval)

    def atr_avg(self, interval: KlineInterval) -> Decimal:
        return self.get(IndicatorType.ATR_AVG, interval)

    def get_adx_full(self, interval: KlineInterval) -> ADXResult:
        """获取完整ADX、+DI、-DI结构体，用于判断多空趋势"""
        indicators = self.current_indicators
        interval_map = {
            KlineInterval.M1: indicators.m1,
            KlineInterval.H1: indicators.h1,
            KlineInterval.H4: indicators.h4,
        }
        interval_data = interval_map.get(interval)
        if not interval_data:
            return ADXResult()

        return interval_data.adx_result

    def get_grid_spacing(self) -> Decimal:
        profile = GRID_PROFILE_MAP[self.product_type]
        h1 = self.current_indicators.h1
        atr_avg = h1.ATR_AVG

        atr = atr_avg if atr_avg > DECIMAL_ZERO else h1.ATR
        if atr <= DECIMAL_ZERO:
            self.logger.warning(f"1H ATR_AVG({atr_avg}) 和 ATR({h1.ATR}) 均无效，用 default_spacing")
            return profile.default_spacing

        spacing = profile.atr_multiplier * atr
        return max(profile.min_spacing, min(spacing, profile.max_spacing))

    def get_tp_converge_mult(self, atr_ratio: Decimal) -> Decimal:
        if atr_ratio < PositionDeviationLimit.NO_ACTION_MAX.value:
            return TpConvergeRatio.NO_ADJUST.value
        elif atr_ratio < PositionDeviationLimit.MEDIUM_START.value:
            return TpConvergeRatio.LIGHT.value
        elif atr_ratio < PositionDeviationLimit.DEEP_START.value:
            return TpConvergeRatio.MEDIUM.value
        else:
            return TpConvergeRatio.DEEP.value

    def is_rsi_extreme(self) -> bool:
        """判断 RSI 是否进入极端区域（超买/超卖），用于过滤脉冲行情，不调整止盈"""
        rsi = self.rsi(KlineInterval.H1)

        if rsi >= RsiThreshold.OVERBOUGHT.value:
            self.logger.info("👀 RSI 超买，触发行情过滤")
            return True

        if rsi <= RsiThreshold.OVERSOLD.value:
            # self.logger.info("👀 RSI 超卖，触发行情过滤")
            return True

        return False

    def is_fast_price_pulse(self) -> bool:
        """判断是否为快速脉冲行情（1小时K线涨跌幅 > 2%）【真正的暴涨、暴跌、插针判断】"""
        indicators = self.current_indicators
        price_change = indicators.h1.PRICE_CHANGE

        if price_change > GridConst.PULSE_THRESHOLD_1H:
            self.logger.info(f"⚡ 1小时K线暴涨暴跌: {price_change:.2%}，触发脉冲过滤")
            return True

        return False

    async def log_all_indicators(self) -> None:
        return
        """打印当前全周期指标数值，用于调试/监控"""
        indicators = await self._get_all_indicators()
        if not indicators:
            self.logger.warning("指标数据为空，请检查数据源是否正常")
            return

        m1 = indicators.m1
        h1 = indicators.h1
        h4 = indicators.h4
        self.logger.info(
            f"【时间】:{m1.timestamp} 【1分钟】RSI: {m1.RSI_24} | ADX: {m1.adx_result} | ATR: {m1.ATR} | ATR_AVG: {m1.ATR_AVG} | 涨跌幅: {m1.PRICE_CHANGE:.2%}"
        )
        self.logger.info(
            f"【时间】:{m1.timestamp} 【1小时】RSI: {h1.RSI_24} | ADX: {h1.adx_result} | ATR: {h1.ATR} | ATR_AVG: {h1.ATR_AVG} | 涨跌幅: {h1.PRICE_CHANGE:.2%}"
        )
        self.logger.info(
            f"【时间】:{m1.timestamp} 【4小时】RSI: {h4.RSI_24} | ADX: {h4.adx_result} | ATR: {h4.ATR} | ATR_AVG: {h4.ATR_AVG} | 涨跌幅: {h4.PRICE_CHANGE:.2%}"
        )
