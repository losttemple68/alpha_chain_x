# Copyright (c) 2026 losttemple
# Licensed under the MIT License with Additional Terms. See LICENSE for details.

import asyncio
from datetime import datetime
import time
from typing import List, Optional, Dict, Type
from alpha_chain_x.core.interfaces.exchange_client_interface import IExchangeClient
from alpha_chain_x.models.enums.backtest_enum import PREHEAT_M1_COUNT, KlineInterval
from alpha_chain_x.models.enums.exchange_enum import Exchange, ProductType, Symbol
from alpha_chain_x.models.pydantic_models.internal.exchange.market import Kline, KlineData
from alpha_chain_x.services.external.exchange.clients.binance_futures_client import BinanceFutureClient
from alpha_chain_x.services.external.exchange.clients.binance_spot_client import BinanceSpotClient
from alpha_chain_x.services.external.exchange.data_adapters.binance.binance_futures_transformer import BinanceFuturesTransformer
from alpha_chain_x.services.external.exchange.data_adapters.binance.binance_spot_transformer import BinanceSpotTransformer
from alpha_chain_x.infrastructure.logging.logger_factory import logger
from alpha_chain_x.services.external.exchange.exchange_constants import EXCHANGE_FETCH_SLEEP_SEC, KLINE_MAX_PAGE_LIMIT, M1_INTERVAL_MS


class ExchangeMarketService:
    """【行情服务】公开数据，不需要账号密码"""

    EXCHANGE_ADAPTERS: Dict[Exchange, Dict[ProductType, Type[IExchangeClient]]] = {
        Exchange.BINANCE: {
            ProductType.USDT_FUTURES: BinanceFutureClient,
            ProductType.SPOT: BinanceSpotClient,
        }
    }

    EXCHANGE_TRANSFORMER_MAP: Dict[Exchange, Dict[ProductType, Type[any]]] = {
        Exchange.BINANCE: {
            ProductType.USDT_FUTURES: BinanceFuturesTransformer,
            ProductType.SPOT: BinanceSpotTransformer,
        }
    }

    def __init__(self, exchange: str):
        try:
            self.exchange_enum = Exchange(exchange)
        except ValueError:
            raise ValueError(f"不支持的交易所: {exchange}")

        self.exchange = exchange
        self._client_cache: Dict[ProductType, IExchangeClient] = {}

    def _get_client(self, product_type: ProductType) -> Optional[IExchangeClient]:
        exchange_map = self.EXCHANGE_ADAPTERS.get(self.exchange_enum)
        if not exchange_map:
            logger.warning(f"交易所 {self.exchange_enum} 未配置适配器")
            return None

        client_cls = exchange_map.get(product_type)
        if not client_cls:
            logger.warning(f"交易所 {self.exchange_enum} 不支持产品类型: {product_type}")
            return None

        if product_type not in self._client_cache:
            # 行情客户端无密钥，传 None
            self._client_cache[product_type] = client_cls(None, None)
        return self._client_cache[product_type]

    def _get_transformer(self, product_type: ProductType) -> Optional[Type[any]]:
        exchange_cfg = self.EXCHANGE_TRANSFORMER_MAP.get(self.exchange_enum)
        if exchange_cfg is None:
            logger.warning(f"交易所【{self.exchange_enum}】没有配置转换器映射")
            return None

        transformer_cls = exchange_cfg.get(product_type)
        if transformer_cls is None:
            logger.warning(f"交易所【{self.exchange_enum}】产品类型【{product_type}】无匹配转换器")
            return None

        return transformer_cls

    async def get_klines(
        self,
        symbol: str,
        start_time: Optional[int] = None,
        end_time: Optional[int] = None,
        limit: Optional[int] = KLINE_MAX_PAGE_LIMIT,
        interval: KlineInterval = KlineInterval.M1,
        product_type: ProductType = ProductType.USDT_FUTURES
    ) -> Optional[KlineData]:
        """获取K线数据【公开接口】"""
        try:
            client = self._get_client(product_type)
            if not client:
                return None

            transformer_cls = self._get_transformer(product_type)
            if not transformer_cls:
                return None

            bars = await client.get_klines(
                symbol=symbol,
                interval=interval,
                start_time=start_time,
                end_time=end_time,
                limit=limit,
                product_type=product_type
            )
            if not bars:
                return None

            logger.debug(f"获取K线数据 | bars={len(bars)} exchange={self.exchange} symbol={symbol} interval={interval} start_time={start_time} end_time={end_time}")
            kline_items = transformer_cls.transform_kline_info(bars)

            return KlineData(
                symbol=Symbol(symbol),
                interval=interval,
                data=kline_items,
                start_ts=start_time if start_time else kline_items[0].open_time,
                end_ts=end_time if end_time else kline_items[-1].open_time
            )

        except Exception as e:
            logger.exception(f"获取K线失败: {e}")
            return None

    async def fetch_warmup_m1_klines(
        self,
        symbol: str,
        target_count: int = PREHEAT_M1_COUNT,
        product_type: ProductType = ProductType.USDT_FUTURES,
        page_limit: int = KLINE_MAX_PAGE_LIMIT,
        end_ts: Optional[int] = None,
    ) -> List[Kline]:
        """
        M1分钟K线分页回溯预热拉取
        接口强制要求同时传入start_time + end_time，动态计算区间，禁止传0/None
        规则：每轮 start = end - page_limit * 60000ms
        """
        if target_count <= 0:
            logger.warning(f"[{symbol}] target_count 数值非法: {target_count}")
            return []

        collected: List[Kline] = []
        current_end_ts = end_ts if end_ts is not None else int(time.time() * 1000)

        logger.info(
            f"[{symbol}] M1 K线预热开始 | 目标条数:{target_count} 回溯截止时间戳:{current_end_ts}"
        )

        max_loop_times = 200
        loop_count = 0

        while len(collected) < target_count and loop_count < max_loop_times:
            loop_count += 1

            # 动态计算本轮起始时间，满足接口必须双参数要求
            time_span = page_limit * M1_INTERVAL_MS
            current_start_ts = current_end_ts - time_span
            logger.debug(f"[{symbol}] M1 K线分页回溯 | start_ts={current_start_ts} end_ts={current_end_ts}, \
                    start_date={datetime.fromtimestamp(current_start_ts / 1000)}, end_date={datetime.fromtimestamp(current_end_ts / 1000)}")
            resp = await self.get_klines(
                symbol=symbol,
                start_time=current_start_ts,
                end_time=current_end_ts,
                limit=page_limit,
                interval=KlineInterval.M1,
                product_type=product_type,
            )

            # 无更多数据直接退出循环
            if not resp or not resp.data:
                logger.info(f"[{symbol}] 区间内无更多历史K线，分页拉取终止")
                break

            page_bars = resp.data
            collected.extend(page_bars)

            logger.info(
                f"[{symbol}] 第{loop_count}轮分页 | 本页{len(page_bars)}根 累计{len(collected)}/{target_count}"
            )

            # 兜底：单页仅返回1根K线，无法继续向前翻页，避免死循环
            if len(page_bars) == 1:
                logger.warning(f"[{symbol}] 已拉取到最早历史K线，退出循环")
                break

            # 更新下一轮结束时间：本页最早K线时间-1ms，避免重复获取同一条K线
            earliest_bar = page_bars[0]
            next_end_ts = earliest_bar.open_time - 1

            # 时间戳不再向前移动，终止防止死循环
            if next_end_ts == current_end_ts:
                logger.warning(f"[{symbol}] 分页时间戳无更新，停止拉取")
                break

            current_end_ts = next_end_ts

            # 接口限流休眠
            await asyncio.sleep(EXCHANGE_FETCH_SLEEP_SEC)

        # 截断只保留最新 target_count 条K线
        if len(collected) > target_count:
            collected = collected[-target_count:]

        # 强制按开盘时间升序排序，保证时序由旧到新
        collected.sort(key=lambda x: x.open_time)

        logger.info(f"[{symbol}] M1预热完成，最终有效K线数量：{len(collected)}")
        return collected
