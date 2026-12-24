# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import bisect
from decimal import Decimal
import time
from typing import List, Optional, Deque, Dict, Sequence, Tuple, TypeAlias, cast
from collections import deque
from alpha_chain_x.core.constants import DECIMAL_ZERO
from alpha_chain_x.core.indicators.engine import IndicatorEngine
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.enums.strategy_enums import AtrAvgPeriod, IndicatorConst, IndicatorType
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import SingleIntervalIndicators, SymbolIndicators
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline
from alpha_chain_x.models.pydantic_models.internal.strategy.factor_model import AggBarState, FactorConfig
from alpha_chain_x.utils.number_utils import cast_decimal, cast_ts
from alpha_chain_x.utils.strategy.kline_aggregator import KLineAggregator
from alpha_chain_x.infrastructure.logging.logger_factory import factor_logger
from datetime import datetime

Ts: TypeAlias = int
Dec: TypeAlias = Decimal
ZERO_DEC = DECIMAL_ZERO
FACTOR_MAX_M1_LIMIT = 22000

# 大周期K线滑动窗口最大保留数量（覆盖14周期指标+冗余）
_H1_MAX_KEEP = 300
_H4_MAX_KEEP = 100
_D1_MAX_KEEP = 60


def check_kline_strict_time_asc_and_m1_interval(
    bars: List[Kline]
) -> Tuple[bool, Optional[str], Optional[int], Optional[Kline], Optional[Kline]]:
    """
    双重校验：
    1. open_time 严格单调递增（不能相等、不能倒退）
    2. 相邻两根间隔严格等于 60000ms 标准1分钟K线
    返回：(是否合法, 错误描述, 异常下标, 前一根K线, 当前异常K线)
    """
    if len(bars) <= 1:
        return True, None, None, None, None

    prev_bar = bars[0]
    for idx in range(1, len(bars)):
        curr_bar = bars[idx]
        delta_ms = curr_bar.open_time - prev_bar.open_time

        # 校验1：不能回退/同时间戳
        if curr_bar.open_time <= prev_bar.open_time:
            msg = f"时间非严格升序，前open_time={prev_bar.open_time}，当前={curr_bar.open_time}"
            return False, msg, idx, prev_bar, curr_bar

        # 校验2：强制M1间隔=60000ms
        if delta_ms != 60000:
            msg = (
                f"非标准1分钟K线，间隔{delta_ms}ms，要求60000ms, "
                f"prev_open_time={prev_bar.open_time}, curr_open_time={curr_bar.open_time}"
            )
            return False, msg, idx, prev_bar, curr_bar

        prev_bar = curr_bar

    return True, None, None, None, None


class FactorComputeService:
    _INDICATOR_FUNC_MAP = {
        IndicatorType.RSI_24: IndicatorEngine.rsi,
        IndicatorType.ATR: IndicatorEngine.atr,
    }

    def __init__(self, symbol: str, max_m1_limit: int = FACTOR_MAX_M1_LIMIT, config: Optional[FactorConfig] = None):
        if max_m1_limit <= 0:
            raise ValueError("max_m1_limit 必须大于 0")

        self.symbol = symbol
        self.max_m1_limit = max_m1_limit
        self.cfg = config or FactorConfig()

        # M1缓存
        self.m1_list: Deque[Kline] = deque(maxlen=max_m1_limit)
        # 大周期固定长度双端队列，自动淘汰旧K线，解决数组无限变长问题
        self.h1_list: Deque[Kline] = deque(maxlen=_H1_MAX_KEEP)
        self.h4_list: Deque[Kline] = deque(maxlen=_H4_MAX_KEEP)
        self.d1_list: Deque[Kline] = deque(maxlen=_D1_MAX_KEEP)
        self._last_m1_ts: Ts = 0

        # 增量聚合窗口状态
        self._h1_state = AggBarState()
        self._h4_state = AggBarState()
        self._d1_state = AggBarState()
        self._last_h1_ts: Ts = 0
        self._last_h4_ts: Ts = 0
        self._last_d1_ts: Ts = 0
        self._is_warmed_up = False

        # ========== 废弃窗口滑动ATR，改用Wilder递归RMA单变量存储（TV标准） ==========
        self.rma_atr_m1: Optional[Dec] = None
        self.rma_atr_h1: Optional[Dec] = None
        self.rma_atr_h4: Optional[Dec] = None

        self._warmup_building = False

        self._last_indicator_cache: SymbolIndicators = SymbolIndicators()

    def reset(self) -> None:
        self.m1_list.clear()
        self.h1_list.clear()
        self.h4_list.clear()
        self.d1_list.clear()
        self._last_m1_ts = 0

        self._h1_state = AggBarState()
        self._h4_state = AggBarState()
        self._d1_state = AggBarState()
        self._last_h1_ts = 0
        self._last_h4_ts = 0
        self._last_d1_ts = 0

        # 重置Wilder RMA平滑缓存，分段重算时清空状态
        self.rma_atr_m1 = None
        self.rma_atr_h1 = None
        self.rma_atr_h4 = None

        self._warmup_building = False
        self._last_indicator_cache = SymbolIndicators()
        if self.cfg.verbose_log:
            factor_logger.debug(f"[{self.symbol}] 实例完整重置")

        # 是否预热
        self._is_warmed_up = False

    def is_warmed_up(self) -> bool:
        return self._is_warmed_up

    def _get_snapshot(self) -> List[Kline]:
        return list(self.m1_list)

    def _sort_and_check_bar_seq(self, bars: Sequence[Kline]) -> List[Kline]:
        valid_bars = [b for b in bars if b.open_time is not None]
        if not valid_bars:
            return []

        sorted_bars = sorted(valid_bars, key=lambda x: cast_ts(x.open_time))
        prev_ts = cast_ts(sorted_bars[0].open_time)
        for bar in sorted_bars[1:]:
            curr_ts = cast_ts(bar.open_time)
            if curr_ts <= prev_ts:
                factor_logger.warning(f"[{self.symbol}] 批量K线存在时序错乱，丢弃脏数据")
                return self._remove_dup_ts_bars(sorted_bars)
            prev_ts = curr_ts

        return sorted_bars

    def _remove_dup_ts_bars(self, bars: List[Kline]) -> List[Kline]:
        ts_map: Dict[Ts, Kline] = {}
        for b in bars:
            ts_map[cast_ts(b.open_time)] = b
        return sorted(ts_map.values(), key=lambda x: cast_ts(x.open_time))

    def _check_bar_order(self, new_ts: Optional[int]) -> bool:
        ts = cast_ts(new_ts)
        if ts == 0:
            factor_logger.warning(f"[{self.symbol}] K线open_time为空，丢弃")
            return False
        if self._last_m1_ts == 0:
            self._last_m1_ts = ts
            return True
        if ts <= self._last_m1_ts:
            factor_logger.warning(f"[{self.symbol}] 时序错乱K线，本地最新:{self._last_m1_ts} 新K:{ts}，跳过")
            return False
        self._last_m1_ts = ts
        return True

    # ------------------------------ Wilder Smoothing RMA 标准实现（TradingView原生） ------------------------------
    def calc_wilder_rma(self, current_val: Dec, period: int, last_rma: Optional[Dec]) -> Dec:
        """
        Wilder移动平均 RMA，DMI/ATR/ADX统一底层算法
        RMA = (上一期RMA * (N-1) + 当前值) / N
        首根K线直接等于当前值
        """
        if last_rma is None:
            return current_val
        p = Decimal(period)
        return (last_rma * (p - Decimal(1)) + current_val) / p

    def _push_atr_m1(self, val: Dec, period: int) -> Dec:
        # 预热仅构建阶段，不更新RMA，直接返回原有值或0
        if self._warmup_building:
            return self.rma_atr_m1 if self.rma_atr_m1 is not None else ZERO_DEC
        new_rma = self.calc_wilder_rma(val, period, self.rma_atr_m1)
        self.rma_atr_m1 = new_rma
        return new_rma

    def _push_atr_h1(self, val: Dec, period: int) -> Dec:
        if self._warmup_building:
            return self.rma_atr_h1 if self.rma_atr_h1 is not None else ZERO_DEC
        new_rma = self.calc_wilder_rma(val, period, self.rma_atr_h1)
        self.rma_atr_h1 = new_rma
        return new_rma

    def _push_atr_h4(self, val: Dec, period: int) -> Dec:
        if self._warmup_building:
            return self.rma_atr_h4 if self.rma_atr_h4 is not None else ZERO_DEC
        new_rma = self.calc_wilder_rma(val, period, self.rma_atr_h4)
        self.rma_atr_h4 = new_rma
        return new_rma

    def _batch_fill_atr_common(
        self,
        bars: List[Kline],
        period: int,
        rma_attr: str,
        trigger_bar_flags: Optional[List[bool]] = None
    ) -> Dec:
        """
        批量回溯计算稳态RMA，支持按聚合新Bar标记触发迭代（对齐增量逻辑）
        """
        setattr(self, rma_attr, None)
        bar_count = len(bars)
        if bar_count < period:
            return ZERO_DEC

        atr_series = IndicatorEngine.atr_series(bars, IndicatorConst.ATR_DEFAULT)
        rma_val: Optional[Dec] = None

        if trigger_bar_flags is None:
            # 无触发标记：每一根都迭代（纯历史回溯）
            for val in atr_series:
                rma_val = self.calc_wilder_rma(val, period, rma_val)
        else:
            # 有触发标记：仅新生成聚合Bar才迭代RMA（和增量逻辑完全一致）
            for idx, val in enumerate(atr_series):
                if trigger_bar_flags[idx]:
                    rma_val = self.calc_wilder_rma(val, period, rma_val)

        setattr(self, rma_attr, rma_val)
        if self.cfg.verbose_log:
            factor_logger.debug(f"{period}周期批量Wilder ATR均值[{rma_attr}] = {rma_val}")

        return rma_val if rma_val is not None else ZERO_DEC

    def _batch_fill_atr_m1(self, bars: List[Kline], period: int) -> Dec:
        return self._batch_fill_atr_common(bars, period, "rma_atr_m1")

    def _batch_fill_atr_h1(self, bars: List[Kline], period: int, triggers: List[bool]) -> Dec:
        return self._batch_fill_atr_common(bars, period, "rma_atr_h1", triggers)

    def _batch_fill_atr_h4(self, bars: List[Kline], period: int, triggers: List[bool]) -> Dec:
        return self._batch_fill_atr_common(bars, period, "rma_atr_h4", triggers)

    # ------------------------------ 增量聚合核心（修复满窗判断 >=） ------------------------------
    def _update_agg_state(
        self,
        state: AggBarState,
        out_list: Deque[Kline],
        kline: Kline,
        span_ms: int,
        full_bar_num: int,
    ) -> bool:
        open_time = cast(Ts, kline.open_time)
        if state.count == 0:
            window_start = (open_time // span_ms) * span_ms
            state.window_start = window_start
            state.window_end = window_start + span_ms
            state.open = kline.open
            state.high = kline.high
            state.low = kline.low
            state.close = kline.close
            state.volume = kline.volume
            state.open_time = open_time
            state.close_time = kline.close_time
            state.count = 1
            return False

        if open_time < state.window_end:
            # 同窗口更新高低收量
            if kline.high > cast_decimal(state.high):
                state.high = kline.high
            if kline.low < cast_decimal(state.low):
                state.low = kline.low
            state.close = kline.close
            state.volume += kline.volume
            state.close_time = kline.close_time
            state.count += 1
            return False
        else:
            has_new = False
            # 修复：>= 兼容窗口内多于标准根数场景，不会丢失聚合K线
            if state.count >= full_bar_num:
                out_list.append(Kline(
                    open_time=state.window_start,
                    close_time=state.close_time,
                    open=cast_decimal(state.open),
                    high=cast_decimal(state.high),
                    low=cast_decimal(state.low),
                    close=cast_decimal(state.close),
                    volume=state.volume
                ))
                has_new = True
            # 新建下一个时间窗口
            window_start = (open_time // span_ms) * span_ms
            state.window_start = window_start
            state.window_end = window_start + span_ms
            state.open = kline.open
            state.high = kline.high
            state.low = kline.low
            state.close = kline.close
            state.volume = kline.volume
            state.open_time = open_time
            state.close_time = kline.close_time
            state.count = 1
            return has_new

    def _init_agg_state(
        self,
        state: AggBarState,
        m1_all: List[Kline],
        out_list: Deque[Kline],
        span_ms: int,
        full_bar_num: int,
    ) -> None:
        """批量聚合后，用末尾剩余M1初始化增量聚合状态"""
        if not m1_all:
            return
        if out_list:
            last_ts = cast(Ts, out_list[-1].open_time)
            start_ts = last_ts + span_ms
            # bisect兼容低版本python，传入列表+匹配值
            ts_list = [cast(Ts, bar.open_time) for bar in m1_all]
            idx = bisect.bisect_left(ts_list, start_ts)
            remain_bars = m1_all[idx:]
        else:
            remain_bars = m1_all
        for bar in remain_bars:
            self._update_agg_state(state, out_list, bar, span_ms, full_bar_num)

    # ------------------------------ 指标计算 ------------------------------
    def _calc_indicator_safe(self, data: List[Kline], field_name: IndicatorType) -> Dec:
        if not data:
            return ZERO_DEC
        period = IndicatorConst.get_period(field_name)
        calc_func = self._INDICATOR_FUNC_MAP.get(field_name)
        if not calc_func:
            factor_logger.error(f"[{self.symbol}] 不支持指标{field_name}")
            return ZERO_DEC
        try:
            return calc_func(data, period)
        except Exception as e:
            factor_logger.exception(f"[{self.symbol}] 指标{field_name}计算异常: {str(e)}")
            return ZERO_DEC

    @staticmethod
    def _safe_price_change(bar: Kline) -> Dec:
        o = bar.open or ZERO_DEC
        c = bar.close or ZERO_DEC
        return ZERO_DEC if o == ZERO_DEC else (c - o) / o

    def _calc_single_m1_indicator(
        self,
        m1_arr: List[Kline],
        batch_init: bool = False,
    ) -> SingleIntervalIndicators:
        res = SingleIntervalIndicators()
        bar_num = len(m1_arr)
        min_bar = self.cfg.min_m1_bar
        period = AtrAvgPeriod.M1.value
        if bar_num < min_bar:
            return res
        latest = m1_arr[-1]
        res.PRICE_CHANGE = self._safe_price_change(latest)
        res.timestamp = cast_ts(latest.open_time)
        res.ATR = self._calc_indicator_safe(m1_arr, IndicatorType.ATR)
        if batch_init:
            res.ATR_AVG = self._batch_fill_atr_m1(m1_arr, period)
        else:
            res.ATR_AVG = self._push_atr_m1(res.ATR, period)
        res.RSI_24 = self._calc_indicator_safe(m1_arr, IndicatorType.RSI_24)
        res.adx_result = IndicatorEngine.adx_all(m1_arr, IndicatorConst.get_period(IndicatorType.ADX))

        return res

    def _calc_single_h1_indicator(
        self,
        h1_arr: Deque[Kline],
        batch_init: bool = False,
        has_new_bar: bool = False
    ) -> SingleIntervalIndicators:
        res = SingleIntervalIndicators()
        bar_num = len(h1_arr)
        min_bar = self.cfg.min_h1_bar
        trend_min = self.cfg.h1_trend_min_bar
        period = AtrAvgPeriod.H1.value
        if bar_num < min_bar:
            return res

        latest = h1_arr[-1]
        res.PRICE_CHANGE = self._safe_price_change(latest)
        res.timestamp = cast_ts(latest.open_time)
        h1_list = list(h1_arr)
        res.ATR = self._calc_indicator_safe(h1_list, IndicatorType.ATR)
        if batch_init:
            res.ATR_AVG = self.rma_atr_h1 or ZERO_DEC
        elif has_new_bar:
            res.ATR_AVG = self._push_atr_h1(res.ATR, period)
        else:
            res.ATR_AVG = self.rma_atr_h1 if self.rma_atr_h1 is not None else ZERO_DEC

        if bar_num >= trend_min:
            res.RSI_24 = self._calc_indicator_safe(h1_list, IndicatorType.RSI_24)
            res.adx_result = IndicatorEngine.adx_all(h1_list, IndicatorConst.get_period(IndicatorType.ADX))
            if self.cfg.verbose_log and has_new_bar:
                factor_logger.debug(
                    f"H1 time: {datetime.fromtimestamp(res.timestamp / 1000)}, "
                    f"res.adx_result: {res.adx_result}, "
                    f"len_h1_arr: {bar_num}, "
                    f"has_new_bar: {has_new_bar}"
                )

        return res

    def _calc_single_h4_indicator(
        self,
        h4_arr: Deque[Kline],
        batch_init: bool = False,
        has_new_bar: bool = False,
    ) -> SingleIntervalIndicators:
        """
        计算H4周期指标
        关键修正：包含当前未完成的窗口，使时间戳和指标值实时更新
        """
        res = SingleIntervalIndicators()
        min_bar = self.cfg.min_h4_bar
        trend_min = self.cfg.h4_trend_min_bar
        period = AtrAvgPeriod.H4.value

        # ========== 1. 构建用于计算的K线列表（包含未完成窗口） ==========
        h4_list = list(h4_arr)  # 已完成的H4 K线

        # 检查当前是否有未完成的窗口（状态中有数据但尚未形成完整K线）
        has_incomplete = self._h4_state.count > 0

        # 如果存在未完成窗口，构建一个临时K线追加到列表末尾
        if has_incomplete:
            incomplete_kline = Kline(
                open_time=self._h4_state.window_start,  # 使用对齐的窗口起始时间
                close_time=int(time.time() * 1000),     # 临时使用当前时间
                open=cast_decimal(self._h4_state.open),
                high=cast_decimal(self._h4_state.high),
                low=cast_decimal(self._h4_state.low),
                close=cast_decimal(self._h4_state.close),
                volume=self._h4_state.volume
            )
            h4_list.append(incomplete_kline)

            if self.cfg.verbose_log:
                factor_logger.debug(
                    f"[{self.symbol}] H4未完成窗口 | "
                    f"窗口起始:{self._h4_state.window_start} "
                    f"当前M1数量:{self._h4_state.count}/240 "
                    f"open:{self._h4_state.open} high:{self._h4_state.high} "
                    f"low:{self._h4_state.low} close:{self._h4_state.close}"
                )

        bar_num = len(h4_list)

        # ========== 2. 检查K线数量是否满足最低要求 ==========
        if bar_num < min_bar:
            if self.cfg.verbose_log:
                factor_logger.debug(
                    f"[{self.symbol}] H4 K线数量不足最小阈值 {bar_num}/{min_bar}，跳过计算"
                )
            # 即使跳过指标计算，也尝试更新时间戳
            if has_incomplete and h4_list:
                res.timestamp = self._h4_state.window_start
            return res

        # ========== 3. 获取最新K线用于价格变化计算 ==========
        latest = h4_list[-1]
        res.PRICE_CHANGE = self._safe_price_change(latest)
        res.timestamp = cast_ts(latest.open_time)  # 使用窗口起始时间

        # ========== 4. 计算ATR（基于完整的K线列表，包含未完成窗口） ==========
        # 注意：未完成窗口的ATR计算可能略有偏差，但时间戳实时更新更重要
        # 如果希望ATR仅基于已完成K线，可传 h4_arr，但时间戳会滞后
        res.ATR = self._calc_indicator_safe(h4_list, IndicatorType.ATR)

        # ========== 5. 计算ATR_AVG (Wilder RMA) ==========
        if batch_init:
            res.ATR_AVG = self.rma_atr_h4 or ZERO_DEC
        elif has_new_bar:
            # 新完成的H4 K线触发RMA更新
            res.ATR_AVG = self._push_atr_h4(res.ATR, period)
        else:
            # 没有新K线完成，复用已有RMA值
            res.ATR_AVG = self.rma_atr_h4 if self.rma_atr_h4 is not None else ZERO_DEC

        # ========== 6. 计算趋势指标 (RSI, ADX) ==========
        if bar_num >= trend_min:
            res.RSI_24 = self._calc_indicator_safe(h4_list, IndicatorType.RSI_24)
            res.adx_result = IndicatorEngine.adx_all(
                h4_list,
                IndicatorConst.get_period(IndicatorType.ADX)
            )

            if self.cfg.verbose_log:
                factor_logger.debug(
                    f"H4 time: {datetime.fromtimestamp(res.timestamp / 1000)}, "
                    f"res.adx_result: {res.adx_result}, "
                    f"len_h4_list: {bar_num}, "
                    f"has_new_bar: {has_new_bar}, "
                    f"has_incomplete: {has_incomplete}"
                )

        return res

    # ------------------------------ 增量单根接口（验证脚本append_single_bar专用） ------------------------------
    def append_single_bar(self, new_bar: Kline) -> SymbolIndicators:
        empty = SymbolIndicators()
        if new_bar is None:
            factor_logger.error(f"[{self.symbol}] 收到空K线对象")
            return empty
        if not self._check_bar_order(new_bar.open_time):
            return self._last_indicator_cache
        self.m1_list.append(new_bar)
        # 增量聚合生成大周期K线
        h1_span, h1_num = KLineAggregator._INTERVAL_CFG[KlineInterval.H1]
        new_h1 = self._update_agg_state(self._h1_state, self.h1_list, new_bar, h1_span, h1_num)
        h4_span, h4_num = KLineAggregator._INTERVAL_CFG[KlineInterval.H4]
        new_h4 = self._update_agg_state(self._h4_state, self.h4_list, new_bar, h4_span, h4_num)
        # 更新最新大周期时间戳
        if new_h1:
            self._last_h1_ts = cast(Ts, self.h1_list[-1].open_time)
        if new_h4:
            self._last_h4_ts = cast(Ts, self.h4_list[-1].open_time)
        # 计算各周期指标
        snap = self._get_snapshot()
        m1_ind = self._calc_single_m1_indicator(snap)
        h1_ind = self._calc_single_h1_indicator(self.h1_list, has_new_bar=new_h1)
        h4_ind = self._calc_single_h4_indicator(self.h4_list, has_new_bar=new_h4)
        new_cache = SymbolIndicators(m1=m1_ind, h1=h1_ind, h4=h4_ind)
        self._last_indicator_cache = new_cache

        return new_cache

    def _simulate_agg_trigger_points(self, sorted_bars: List[Kline]) -> List[Tuple[bool, bool]]:
        """
        无状态模拟聚合，推演每一根M1会是否生成新H1、H4
        返回和sorted_bars一一对应的 (new_h1, new_h4)
        完全复刻 _update_agg_state 时序逻辑，不修改实例任何成员变量
        """
        from copy import deepcopy
        triggers: List[Tuple[bool, bool]] = []
        h1_span, h1_num = KLineAggregator._INTERVAL_CFG[KlineInterval.H1]
        h4_span, h4_num = KLineAggregator._INTERVAL_CFG[KlineInterval.H4]

        sim_h1_state = deepcopy(self._h1_state)
        sim_h4_state = deepcopy(self._h4_state)
        dummy_deque_h1: Deque[Kline] = deque(maxlen=_H1_MAX_KEEP)
        dummy_deque_h4: Deque[Kline] = deque(maxlen=_H4_MAX_KEEP)

        for bar in sorted_bars:
            nh1 = self._update_agg_state(sim_h1_state, dummy_deque_h1, bar, h1_span, h1_num)
            nh4 = self._update_agg_state(sim_h4_state, dummy_deque_h4, bar, h4_span, h4_num)
            triggers.append((nh1, nh4))
        return triggers

    @staticmethod
    def compress_trigger_flags(m1_triggers: List[Tuple[bool, bool]]) -> Tuple[List[bool], List[bool]]:
        """
        将M1粒度的(new_h1, new_h4)标记压缩到大周期蜡烛维度
        返回h1_candle_flags, h4_candle_flags，长度等于最终生成蜡烛数量
        """
        h1_flags: List[bool] = []
        h4_flags: List[bool] = []
        for h1_trig, h4_trig in m1_triggers:
            if h1_trig:
                h1_flags.append(True)
            if h4_trig:
                h4_flags.append(True)
        return h1_flags, h4_flags

    def batch_calc_bars(self, m1_bars: Sequence[Kline]) -> List[SymbolIndicators]:
        self.reset()
        result_list: List[SymbolIndicators] = []
        sorted_bars = self._sort_and_check_bar_seq(m1_bars)
        if not sorted_bars:
            factor_logger.warning(f"[{self.symbol}] batch_calc_bars 输入有效K线为空")
            return result_list
        total = len(sorted_bars)
        if self.cfg.verbose_log:
            factor_logger.info(f"[{self.symbol}] 【高性能等价模式】批量计算因子，M1总数: {total}")

        # ========= 阶段1：推演聚合触发事件（new_h1/new_h4 序列，和append_single_bar完全一致）=========
        triggers = self._simulate_agg_trigger_points(sorted_bars)

        # ========= 阶段2：M1指标批量预计算（无状态窗口指标，安全加速）=========
        m1_atr_period = IndicatorConst.get_period(IndicatorType.ATR)
        m1_rsi_period = IndicatorConst.get_period(IndicatorType.RSI_24)
        m1_adx_period = IndicatorConst.get_period(IndicatorType.ADX)

        full_atr = IndicatorEngine.atr_series(sorted_bars, m1_atr_period) if total >= m1_atr_period else [ZERO_DEC] * total
        full_rsi = IndicatorEngine.rsi_series(sorted_bars, m1_rsi_period)
        full_adx = IndicatorEngine.adx_all_series(sorted_bars, m1_adx_period)

        # ATR_AVG 是Wilder RMA，存在状态依赖，不能直接批量一次性算出；
        # 保留原有逐根迭代逻辑，跟随回放流程自然生成
        m1_atr_avg_period = AtrAvgPeriod.M1.value

        # ========= 阶段3：正式回放，时序、聚合、RMA触发严格对齐append_single_bar =========
        h1_span, h1_num = KLineAggregator._INTERVAL_CFG[KlineInterval.H1]
        h4_span, h4_num = KLineAggregator._INTERVAL_CFG[KlineInterval.H4]

        for idx, bar in enumerate(sorted_bars):
            new_h1_expected, new_h4_expected = triggers[idx]

            # 时序校验 & 推入M1队列（和append_single_bar一致）
            if not self._check_bar_order(bar.open_time):
                result_list.append(self._last_indicator_cache)
                continue
            self.m1_list.append(bar)

            # 驱动大周期聚合
            real_new_h1 = self._update_agg_state(self._h1_state, self.h1_list, bar, h1_span, h1_num)
            real_new_h4 = self._update_agg_state(self._h4_state, self.h4_list, bar, h4_span, h4_num)

            # 防御断言：推演标记必须和实际聚合结果一致，不一致代表逻辑BUG
            if real_new_h1 != new_h1_expected or real_new_h4 != new_h4_expected:
                raise RuntimeError(
                    f"[{self.symbol}] 聚合触发时序不匹配！idx={idx} "
                    f"推演(h1={new_h1_expected},h4={new_h4_expected}) "
                    f"实际(h1={real_new_h1},h4={real_new_h4})"
                )

            # 更新大周期时间戳
            if real_new_h1:
                self._last_h1_ts = cast(Ts, self.h1_list[-1].open_time)
            if real_new_h4:
                self._last_h4_ts = cast(Ts, self.h4_list[-1].open_time)

            # 组装M1指标：直接取用预计算序列，跳过循环内指标引擎调用（核心提速点）
            m1_ind = SingleIntervalIndicators()
            if idx >= self.cfg.min_m1_bar - 1:
                m1_ind.PRICE_CHANGE = self._safe_price_change(bar)
                m1_ind.timestamp = cast(Ts, bar.open_time)
                m1_ind.ATR = full_atr[idx]
                m1_ind.RSI_24 = full_rsi[idx]
                m1_ind.adx_result = full_adx[idx]
                m1_ind.ATR_AVG = self._push_atr_m1(m1_ind.ATR, m1_atr_avg_period)

            # 计算H1/H4指标，has_new_bar严格使用真实聚合标记（控制RMA迭代时机）
            h1_ind = self._calc_single_h1_indicator(self.h1_list, has_new_bar=real_new_h1)
            h4_ind = self._calc_single_h4_indicator(self.h4_list, has_new_bar=real_new_h4)

            sym_ind = SymbolIndicators(m1=m1_ind, h1=h1_ind, h4=h4_ind)
            self._last_indicator_cache = sym_ind
            result_list.append(sym_ind)

            if self.cfg.verbose_log and (idx + 1) % 5000 == 0:
                factor_logger.info(f"[{self.symbol}] 批量计算进度: {idx+1}/{total} ({(idx+1)/total*100:.1f}%)")

        if self.cfg.verbose_log:
            factor_logger.info(f"[{self.symbol}] 高性能等价批量计算完成，共生成 {len(result_list)} 条指标记录")
        return result_list

    def _warmup_only_feed_bar(self, new_bar: Kline) -> Tuple[bool, bool]:
        """
        预热回放专用纯净入口：时序校验 + M1入队 + 聚合H1/H4
        完全跳过指标计算，不更新任何Indicator缓存
        """
        if not self._check_bar_order(new_bar.open_time):
            return False, False
        self.m1_list.append(new_bar)

        h1_span, h1_num = KLineAggregator._INTERVAL_CFG[KlineInterval.H1]
        new_h1 = self._update_agg_state(self._h1_state, self.h1_list, new_bar, h1_span, h1_num)
        h4_span, h4_num = KLineAggregator._INTERVAL_CFG[KlineInterval.H4]
        new_h4 = self._update_agg_state(self._h4_state, self.h4_list, new_bar, h4_span, h4_num)

        if new_h1:
            self._last_h1_ts = cast(Ts, self.h1_list[-1].open_time)
        if new_h4:
            self._last_h4_ts = cast(Ts, self.h4_list[-1].open_time)
        return new_h1, new_h4

    async def warmup_history_m1_bars(self, history_m1_bars: Sequence[Kline]) -> None:
        try:
            if self._is_warmed_up:
                factor_logger.warning(f"[{self.symbol}] 已完成预热，如需重新预热请先调用 reset()")
                return

            # 1. 彻底重置所有状态
            self.reset()
            sorted_bars = self._sort_and_check_bar_seq(history_m1_bars)
            if not sorted_bars:
                factor_logger.warning(f"[{self.symbol}] 预热输入有效K线为空，直接标记预热完成")
                self._is_warmed_up = True
                return

            total_cnt = len(sorted_bars)
            factor_logger.info(f"[{self.symbol}] 开始修正版预热，M1历史K线总量：{total_cnt}")

            # 1. 严格M1时序+间隔校验（仅一次O(n)遍历）
            is_valid, err_msg, err_idx, prev_bar, err_bar = check_kline_strict_time_asc_and_m1_interval(sorted_bars)
            if not is_valid:
                factor_logger.error(
                    f"[{self.symbol}] M1历史K线校验不通过：{err_msg} "
                    f"异常下标：{err_idx} | "
                    f"前一根open_time={prev_bar.open_time} | "
                    f"异常K线open_time={err_bar.open_time}"
                )
                raise ValueError(f"[{self.symbol}] M1 K线时间戳非法，预热终止，原因：{err_msg}")
            factor_logger.info(f"[{self.symbol}] ✅ K线时序校验通过：全部open_time严格单调递增，无重复/倒序")

            # 2. 超长K线告警：deque会截断，提示RMA使用原始完整序列计算
            if total_cnt > self.max_m1_limit:
                factor_logger.warning(
                    f"[{self.symbol}] 历史K线{total_cnt}条超过队列上限{self.max_m1_limit}，"
                    "deque会自动丢弃最早数据；ATR RMA基于完整原始K线回溯计算"
                )

            # 3. 推演聚合触发标记（用于RMA批量回填对齐增量触发规则）
            all_triggers = self._simulate_agg_trigger_points(sorted_bars)
            h1_candle_flags, h4_candle_flags = self.compress_trigger_flags(all_triggers)

            # 4. 纯结构构建阶段：只入队+聚合，绝不跑任何指标
            for idx, bar in enumerate(sorted_bars):
                self._warmup_only_feed_bar(bar)
                if self.cfg.verbose_log and (idx + 1) % 2000 == 0:
                    factor_logger.info(f"[{self.symbol}] 预热结构构建进度 {idx+1}/{total_cnt}")

            # 5. 批量回溯稳态RMA（使用原始完整sorted_bars，而非截断deque）
            self._batch_fill_atr_m1(sorted_bars, AtrAvgPeriod.M1.value)
            self._batch_fill_atr_h1(list(self.h1_list), AtrAvgPeriod.H1.value, h1_candle_flags)
            self._batch_fill_atr_h4(list(self.h4_list), AtrAvgPeriod.H4.value, h4_candle_flags)

            # 强制刷新H1/H4最新快照，重算ADX、RSI‑24，解决预热ADX错误
            snap_m1 = self._get_snapshot()
            final_m1_ind = self._calc_single_m1_indicator(snap_m1, batch_init=True)
            final_h1_ind = self._calc_single_h1_indicator(self.h1_list, batch_init=True, has_new_bar=False)
            final_h4_ind = self._calc_single_h4_indicator(self.h4_list, batch_init=True, has_new_bar=False)
            self._last_indicator_cache = SymbolIndicators(m1=final_m1_ind, h1=final_h1_ind, h4=final_h4_ind)

            # ====================== 阶段3：预热完成标记 ======================
            self._is_warmed_up = True
            factor_logger.info(
                f"[{self.symbol}] 修正版预热完成 | "
                f"M1缓存:{len(self.m1_list)} H1聚合:{len(self.h1_list)} H4聚合:{len(self.h4_list)} | "
                f"M1最终ATR_RMA:{self.rma_atr_m1}, H1:{self.rma_atr_h1}, H4:{self.rma_atr_h4}"
            )

        except Exception as e:
            factor_logger.exception(f"[{self.symbol}] warmup_history_m1_bars 预热异常: {str(e)}")
            raise
