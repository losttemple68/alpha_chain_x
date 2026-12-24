# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import bisect
from typing import Dict, Optional

from alpha_chain_x.core.strategy.base.trading_strategy import BaseTradingStrategy
from alpha_chain_x.core.strategy.service.factor_service import FactorService
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import (
    ADXResult,
    SingleIntervalIndicators,
    SymbolIndicators,
)
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline
from alpha_chain_x.repository.market.indicator_history_repo import IndicatorHistoryRepo
from alpha_chain_x.utils.common_utils import ts_to_iso


class MockFactorService(FactorService):
    _CACHE_KEYS = (KlineInterval.M1, KlineInterval.H1, KlineInterval.H4)

    def __init__(self, strategy: BaseTradingStrategy):
        super().__init__(strategy)
        self.strategy = strategy
        self.cache: Dict[KlineInterval, Dict[int, SingleIntervalIndicators]] = {
            KlineInterval.M1: {},
            KlineInterval.H1: {},
            KlineInterval.H4: {},
        }
        self.sorted_ts: Dict[KlineInterval, list[int]] = {
            KlineInterval.M1: [],
            KlineInterval.H1: [],
            KlineInterval.H4: [],
        }
        self.logger.info("MockFactorService init-------------------")

    @classmethod
    def _norm_interval(cls, raw) -> Optional[KlineInterval]:
        if raw is None:
            return None
        if isinstance(raw, KlineInterval):
            return raw
        try:
            return KlineInterval(str(raw).lower())
        except ValueError:
            return None

    def reset(self) -> None:
        for key in self.cache:
            self.cache[key].clear()
            self.sorted_ts[key].clear()

    def _find_nearest_le(
        self, key: KlineInterval, current_ts: int
    ) -> Optional[SingleIntervalIndicators]:
        ts_list = self.sorted_ts[key]
        if not ts_list:
            self.logger.warning(
                f"[_find_nearest_le] key={key.value} ts_list EMPTY, current_ts={current_ts} "
                f"({ts_to_iso(current_ts)})"
            )
            return None

        idx = bisect.bisect_right(ts_list, current_ts)

        if idx <= 0:
            self.logger.warning(
                f"[_find_nearest_le] key={key.value} NO MATCH: current_ts={current_ts} "
                f"({ts_to_iso(current_ts)}) is EARLIER than min_ts="
                f"{ts_list[0]}({ts_to_iso(ts_list[0])})"
            )
            return None

        return self.cache[key][ts_list[idx - 1]]

    async def push_indicator(self, interval, indicator: SingleIntervalIndicators):
        key = self._norm_interval(interval)
        if key is None or key not in self.cache:
            self.logger.warning(
                f"[push_indicator] unknown interval={interval!r}, ignored"
            )
            return
        ts = indicator.timestamp
        if ts in self.cache[key]:
            return
        self.cache[key][ts] = indicator
        self.sorted_ts[key].append(ts)
        self.sorted_ts[key].sort()

    async def load_indicator_cache(self, start_ts: int, end_ts: int | None):
        exchange = self.strategy.exchange
        symbol = self.strategy.symbol
        LOOKBACK_MS = 4 * 60 * 60 * 1000  # 往回找4小时
        query_begin_ts = max(0, start_ts - LOOKBACK_MS)

        raw_rows = await IndicatorHistoryRepo.fetch_raw_rows(
            exchange=exchange,
            symbol=symbol,
            begin_ts=query_begin_ts,
            end_ts=end_ts
        )

        if not raw_rows:
            self.logger.warning(
                f"[load_indicator_cache] NO ROWS from DB! "
                f"check exchange/symbol/begin_ts/end_ts | {exchange}/{symbol} "
                f"query_begin_ts={query_begin_ts} end_ts={end_ts}"
            )
            return

        interval_counter: Dict[str, int] = {}
        skipped_interval_rows = 0

        for row in raw_rows:
            raw_interval = row.interval
            interval_counter[str(raw_interval)] = (
                interval_counter.get(str(raw_interval), 0) + 1
            )

            interval_key = self._norm_interval(raw_interval)
            if interval_key is None or interval_key not in self.cache:
                skipped_interval_rows += 1
                continue

            single = SingleIntervalIndicators(
                ATR=row.atr,
                ATR_AVG=row.atr_avg,
                adx_result=ADXResult(
                    adx=row.adx,
                    plus_di=row.plus_di,
                    minus_di=row.minus_di,
                ),
                RSI_24=row.rsi24,
                PRICE_CHANGE=row.price_change,
                timestamp=row.kline_ts,
            )
            self.cache[interval_key][row.kline_ts] = single

        for k in self._CACHE_KEYS:
            self.sorted_ts[k] = sorted(self.cache[k].keys())

        self.logger.info(
            f"[load_indicator_cache] DONE | m1={len(self.cache[KlineInterval.M1])}, "
            f"h1={len(self.cache[KlineInterval.H1])}, "
            f"h4={len(self.cache[KlineInterval.H4])} "
            f"skipped={skipped_interval_rows} | {exchange}/{symbol}"
        )

    async def fetch_all_indicators(self) -> bool:
        snap = await self._get_all_indicators()
        self.current_indicators = snap
        return True

    async def _get_all_indicators(self) -> SymbolIndicators:
        current_ts = self.strategy._get_current_time()

        m1 = self._find_nearest_le(KlineInterval.M1, current_ts)
        h1 = self._find_nearest_le(KlineInterval.H1, current_ts)
        h4 = self._find_nearest_le(KlineInterval.H4, current_ts)

        out = SymbolIndicators()
        if m1 is not None:
            out.m1 = m1.model_copy(deep=True)
        else:
            self.logger.warning(f"[{current_ts}] missing m1 indicator")

        if h1 is not None:
            out.h1 = h1.model_copy(deep=True)
        else:
            self.logger.warning(f"[{current_ts}] missing h1 indicator, use default zero")

        if h4 is not None:
            out.h4 = h4.model_copy(deep=True)
        else:
            self.logger.warning(f"[{current_ts}] missing h4 indicator, use default zero")

        return out