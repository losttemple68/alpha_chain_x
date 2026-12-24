# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
import time
import redis.asyncio as redis
from typing import Dict, List, Optional

from alpha_chain_x.models.pydantic_models.internal.exchange.indicator import SymbolIndicators
from alpha_chain_x.db.redis.async_redis_serice_manager import get_redis_client
from alpha_chain_x.db.redis.redis_key_patterns import RedisKeyPatterns
from alpha_chain_x.models.enums.backtest_enum import KlineInterval
from alpha_chain_x.models.enums.common import CacheTTL, RedisDB
from alpha_chain_x.models.enums.exchange_enum import Exchange, ProductType, Symbol
from alpha_chain_x.infrastructure.logging.logger_factory import factor_logger
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline
from alpha_chain_x.services.common.factor_compute_service import FactorComputeService
from alpha_chain_x.services.external.exchange.service.market_service import ExchangeMarketService
from alpha_chain_x.utils.common_utils import enum_values


# ======================== 指标工作进程 ========================
class IndicatorWorker:
    def __init__(self):
        self._redis_client: Optional[redis.Redis] = None
        self.market_service_pool: Dict[str, ExchangeMarketService] = {}

        self.EXCHANGES_PRODUCTS = {
            Exchange.BINANCE: [ProductType.USDT_FUTURES],
        }
        # 注意：当前 factor_pool / last_process_ts 仅用 symbol 作为key，不支持同时配置多个product_type

        self.SYMBOLS: List[str] = enum_values(Symbol)
        # 并发信号量控制
        self.semaphore = asyncio.Semaphore(10)          # 日常指标计算并发
        self.warmup_semaphore = asyncio.Semaphore(8)

        # 每个交易对独立Factor实例，保存聚合状态、RMA缓存
        self.factor_pool: Dict[str, FactorComputeService] = {}
        # 记录每个symbol最后处理的M1时间戳，避免重复喂K线
        self.last_process_ts: Dict[str, int] = {}

        for ex_enum in self.EXCHANGES_PRODUCTS.keys():
            ex_str = ex_enum.value
            market_svc = ExchangeMarketService(exchange=ex_str)
            self.market_service_pool[ex_str] = market_svc

        factor_logger.info(f"指标计算交易对: {self.SYMBOLS}")

    async def _get_redis(self) -> Optional[redis.Redis]:
        if self._redis_client:
            return self._redis_client
        try:
            self._redis_client = await get_redis_client(RedisDB.MARKET)
            return self._redis_client
        except Exception:
            factor_logger.error("_get_redis 获取 Redis 客户端失败")
            return None

    async def _get_kline_from_redis(
        self,
        exchange: Exchange,
        product_type: ProductType,
        symbol: str,
        interval: KlineInterval
    ) -> List[Kline]:
        redis_key = RedisKeyPatterns.KLINE_DATA.format(
            exchange=exchange.value,
            product_type=product_type.value,
            symbol=symbol,
            interval=interval.value
        )
        redis_client = await self._get_redis()
        if not redis_client:
            return []

        # factor_logger.debug(f"获取 {redis_key} 数据")
        raw_list = await redis_client.lrange(redis_key, -100, -1)  # type: ignore
        klines: List[Kline] = []
        for js in raw_list:
            try:
                klines.append(Kline.model_validate_json(js))
            except Exception as e:
                factor_logger.warning(f"Kline 解析失败 {symbol}: {e}")

        klines.sort(key=lambda x: x.open_time)
        return klines

    async def _fetch_m1_klines(self, exchange: Exchange, product_type: ProductType, symbol: str):
        # 获取 1min K线
        klines_1m = await self._get_kline_from_redis(exchange, product_type, symbol, KlineInterval.M1)
        return klines_1m

    async def _save_indicators_to_redis(self, exchange: Exchange, symbol: str, indicators: SymbolIndicators):
        redis_client = await self._get_redis()
        if not redis_client:
            return

        try:
            payload = indicators.model_dump_json()
            factor_logger.debug(f"{exchange.value}-{symbol} 指标写入Redis: {payload}")
            redis_key = RedisKeyPatterns.INDICATOR_DATA.format(
                exchange=exchange.value,
                symbol=symbol
            )
            await redis_client.set(redis_key, payload, ex=CacheTTL.FIVE_MINUTES.value)
        except Exception as e:
            factor_logger.error(f"{exchange.value}-{symbol} 指标写入Redis失败: {str(e)}")

    def _log_indicators(self, symbol: str, indicators: SymbolIndicators):
        return
        factor_logger.info(
            f"✅ {symbol} | "
            f"1m_ATR={indicators.m1.ATR:.2f} | 1m_ADX={indicators.m1.adx:.2f} | 1m_RSI={indicators.m1.RSI_24:.2f} | "
            f"4h_ATR={indicators.h4.ATR:.2f} | 4h_ADX={indicators.h4.adx:.2f} | 4h_RSI={indicators.h4.RSI_24:.2f}"
        )

    async def calculate_symbol_indicators(self, exchange: Exchange, product_type: ProductType, symbol: str):
        # 并发限流
        async with self.semaphore:
            try:
                calc_service = self.factor_pool.get(symbol)
                if calc_service is None or not calc_service.is_warmed_up():
                    factor_logger.warning(f"[{symbol}] 实例未预热，跳过本轮")
                    return

                all_bars = await self._fetch_m1_klines(exchange, product_type, symbol)
                # factor_logger.info(f"[{symbol}] 获取 {len(all_bars)} 条 M1 数据")
                if not all_bars:
                    return

                last_handled_ts = self.last_process_ts.get(symbol, 0)
                # 只筛选增量新K线（open_time > 上一次处理时间）
                new_bars = [b for b in all_bars if b.open_time > last_handled_ts]
                if not new_bars:
                    return

                # 逐根推送增量K线
                latest_indicator: Optional[SymbolIndicators] = None
                for bar in new_bars:
                    latest_indicator = calc_service.append_single_bar(bar)
                # 更新最后处理时间戳
                self.last_process_ts[symbol] = new_bars[-1].open_time

                if latest_indicator is None:
                    factor_logger.warning(f"{symbol} 增量推送未生成有效指标")
                    return

                await self._save_indicators_to_redis(exchange, symbol, latest_indicator)
                self._log_indicators(symbol, latest_indicator)
            except Exception as e:
                factor_logger.exception(f"❌ {symbol} 指标计算失败: {e}")

    async def warmup_symbol(self, exchange: Exchange, product_type: ProductType, symbol: str):
        async with self.warmup_semaphore:
            factor_logger.info(f"[{symbol}] 开始执行指标实例预热……")
            calc_svc = FactorComputeService(symbol=symbol)

            now_ms = int(time.time() * 1000)
            try:
                market_service = self.market_service_pool[exchange.value]
                bars = await market_service.fetch_warmup_m1_klines(
                    symbol=symbol,
                    product_type=product_type,
                    end_ts=now_ms,
                )
            except Exception as e:
                factor_logger.exception(f"[{symbol}] 预热拉取K线异常，放弃初始化实例: {e}")
                return

            if bars:
                factor_logger.info(f"[{symbol}] 预热K线数量={len(bars)}, time:{bars[-1].open_time} , time_2:{bars[0].open_time}")
                await calc_svc.warmup_history_m1_bars(bars)
                self.last_process_ts[symbol] = bars[-1].open_time
                self.factor_pool[symbol] = calc_svc
                factor_logger.info(f"[{symbol}] 预热完成，获取K线数量={len(bars)}，最新M1 ts={self.last_process_ts.get(symbol)}")
            else:
                factor_logger.warning(f"[{symbol}] 未拉取到历史K线，实例不加入计算池")

    async def warmup_all_symbols(self, max_retry: int = 3):
        """服务启动全局预热入口，失败自动重试，绝不崩进程"""
        retry_count = 0
        while retry_count < max_retry:
            try:
                factor_logger.info(f"===== 启动全交易对预热阶段（第{retry_count+1}次尝试）=====")
                tasks = []
                for exchange, product_type_list in self.EXCHANGES_PRODUCTS.items():
                    for product_type in product_type_list:
                        for symbol in self.SYMBOLS:
                            tasks.append(self.warmup_symbol(exchange, product_type, symbol))
                # 单个任务异常不中断整体预热
                await asyncio.gather(*tasks, return_exceptions=True)
                factor_logger.info("===== 全部交易对预热执行完成，进入周期更新循环 =====")
                return
            except Exception as e:
                retry_count += 1
                factor_logger.exception(f"全量预热批量执行异常，{max_retry - retry_count}次重试剩余")
                await asyncio.sleep(3)

        factor_logger.error("全量预热多次重试全部失败，继续进入周期循环（部分标的无法计算）")

    async def calculate_all_indicators(self):
        tasks = []
        for exchange, product_type_list in self.EXCHANGES_PRODUCTS.items():
            for product_type in product_type_list:
                for symbol in self.SYMBOLS:
                    tasks.append(self.calculate_symbol_indicators(exchange, product_type, symbol))

        await asyncio.gather(*tasks, return_exceptions=True)

    async def start(self):
        factor_logger.info("🚀 启动指标计算服务：ATR / ADX / RSI (1min + 1h + 4h)")
        await self.warmup_all_symbols()

        loop_sleep_seconds = 60
        factor_logger.info(f"开始执行周期更新（{loop_sleep_seconds}秒）")
        while True:
            try:
                await self.calculate_all_indicators()
            except Exception:
                factor_logger.exception("💥 批量计算异常")

            await asyncio.sleep(loop_sleep_seconds)


async def main():
    worker = IndicatorWorker()
    try:
        await worker.start()
    except KeyboardInterrupt:
        factor_logger.info("🛑 指标服务已停止")


if __name__ == "__main__":
    asyncio.run(main())
